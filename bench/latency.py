"""Dual-session latency under noise: the production code path (one microphone stream feeding Gemini Live captions
and Gemini Live Translate at once) on 4 languages x clean / call-center / street noise at 10, 5 and 0 dB SNR.

Run from the repo root with Google credentials (Vertex AI, project in GOOGLE_CLOUD_PROJECT) and ffmpeg installed:
    python -m bench.latency            # 28 conditions x 2 audio paths, writes bench/results/latency.md
Two audio paths: the raw microphone, and the browser path (the app's 200 Hz rumble filter plus ffmpeg's afftdn
noise reduction, standing in for Chrome's built-in noise suppression, which the app turns on).
Audio is streamed in real time (100 ms chunks), like a browser. Times are from the start of speech.
"""
import array
import asyncio
import math
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

from server.app import fan_out  # noqa: E402
from server.speech import stream_gemini_captions  # noqa: E402
from server.translate import interpret, voice_target  # noqa: E402

HERE = Path(__file__).parent
RATE = 16000
CHUNK = RATE // 10 * 2
# Sessions take about 2 s to open; on a real call that happens while the phone is ringing or being greeted.
LEAD_SECONDS, TAIL_SECONDS = 3.0, 6.0
CAPTION_MODEL = os.getenv("SPEECH_MODEL", "gemini-3.5-transcribe-live")
VOICE_MODEL = os.getenv("TRANSLATE_MODEL", "gemini-3.5-live-translate-preview")
PARALLEL = 7
BROWSER_FILTER = "highpass=f=200,afftdn=nf=-25"
PATHS = ("raw microphone", "browser path")
# (clip, language, listener language, order, what was said, words the translation must carry)
CLIPS = [
    (1, "en-IN", "hi-IN", "QB-4410", "Hi, my order QB-4410 never arrived. The app says delivered but I didn't get "
     "anything. I want a refund please.", ("रिफंड", "पैसे")),
    (2, "hi-IN", "en-IN", "QB-3107", "मेरा ऑर्डर QB-3107 नहीं आया। ऐप में डिलीवर्ड दिख रहा है। मुझे पैसे वापस चाहिए, "
     "सुपरवाइजर से बात कराओ।", ("refund", "money back")),
    (3, "kn-IN", "en-IN", "QB-1042", "ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು.",
     ("refund", "money back")),
    (4, "te-IN", "en-IN", "QB-2048", "నా ఆర్డర్ QB-2048 రాలేదు. యాప్‌లో డెలివర్ అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి.",
     ("refund", "money back")),
]
NOISES = [("clean", None)] + [(f"{kind} {snr} dB", (kind, snr)) for kind in ("call-center", "street") for snr in (10, 5, 0)]


def pcm(path):
    return array.array("h", Path(path).read_bytes())


def rms(samples):
    return math.sqrt(sum(x * x for x in samples) / max(len(samples), 1))


def mix(speech, noise_kind, snr):
    """Speech padded with quiet lead-in and tail, with looping noise under all of it at the given SNR."""
    total = len(speech) + int((LEAD_SECONDS + TAIL_SECONDS) * RATE)
    out = array.array("h", bytes(total * 2))
    lead = int(LEAD_SECONDS * RATE)
    out[lead:lead + len(speech)] = speech
    if noise_kind:
        noise = pcm(HERE / "noise" / f"{noise_kind}.pcm")
        gain = rms(speech) / (rms(noise) * 10 ** (snr / 20))
        for i in range(total):
            out[i] = max(-32768, min(32767, int(out[i] + noise[i % len(noise)] * gain)))
    return out.tobytes()


def browser_path(audio):
    return subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-af", BROWSER_FILTER,
         "-f", "s16le", "-"], input=audio, capture_output=True, check=True,
    ).stdout


def letters(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def char_error_rate(said, heard):
    """Edit distance over letters (punctuation and spaces ignored), so it works for every script."""
    a, b = letters(said), letters(heard)
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1] / max(len(a), 1)


async def run(clip, language, listener, order, said, meaning, noise_name, noise, path=PATHS[0]):
    speech = pcm(HERE / "clips" / f"{clip}.pcm")
    data = mix(speech, *(noise or (None, 0)))
    if path == PATHS[1]:
        data = browser_path(data)
    speech_end = len(speech) / RATE
    marks = {"interim": [], "phrase": [], "voice": []}
    heard, spoken = [], []
    clock = {}

    async def microphone():
        clock["start"] = time.perf_counter()
        for i in range(0, len(data), CHUNK):
            yield data[i:i + CHUNK]
            await asyncio.sleep(0.1)

    def now():
        return time.perf_counter() - clock["start"] - LEAD_SECONDS

    async def on_interim(text):
        marks["interim"].append(now())

    async def on_phrase(text):
        marks["phrase"].append(now())
        heard.append(text)

    async def on_audio(chunk):
        marks["voice"].append(now())

    async def on_text(text):
        spoken.append(text)

    async def on_status(status):
        pass

    pump, (captions, voice) = fan_out(microphone(), 2)
    await asyncio.gather(
        pump,
        stream_gemini_captions(captions, language, RATE, on_interim, on_phrase, model=CAPTION_MODEL, hints=(order,)),
        interpret(voice, RATE, voice_target(language, listener), on_audio, on_status, model=VOICE_MODEL,
                  orders=(order,), on_text=on_text),
    )
    caption, translation = " ".join(heard), "".join(spoken)
    digits = order[3:]
    return {
        "language": language, "noise": noise_name, "path": path,
        "first_word": first(marks["interim"]), "saved_after_end": first(marks["phrase"], speech_end),
        "voice_start": first(marks["voice"]), "voice_end_after_end": last(marks["voice"], speech_end),
        "cer": char_error_rate(said, caption), "order_caption": order in caption,
        "order_voice": digits in re.sub(r"\D", "", translation),
        "meaning": any(word in translation.casefold() for word in meaning),
        "caption": caption, "translation": translation,
    }


def first(times, since=0.0):
    later = [t - since for t in times if t >= since - 0.5]
    return round(later[0], 2) if later else None


def last(times, since=0.0):
    return round(times[-1] - since, 2) if times else None


def median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), 1) if values else None


def worst(values):
    values = [v for v in values if v is not None]
    return round(max(values), 1) if values else None


def table(results):
    return "\n\n".join(f"### {path}\n\n" + path_table([r for r in results if r["path"] == path]) for path in PATHS)


def path_table(results):
    lines = [
        "| Noise | First caption word | Phrase saved after speech ends | Translated voice starts | Translated voice ends after speech | Caption error (CER) | Order no. in caption | Order no. in translation | Meaning kept |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for noise_name, _ in NOISES:
        rows = [r for r in results if r["noise"] == noise_name]
        ok = lambda key: f"{sum(r[key] for r in rows)}/{len(rows)}"  # noqa: E731
        lines.append(
            f"| {noise_name} | {median([r['first_word'] for r in rows])} s (worst {worst([r['first_word'] for r in rows])}) "
            f"| {median([r['saved_after_end'] for r in rows])} s (worst {worst([r['saved_after_end'] for r in rows])}) "
            f"| {median([r['voice_start'] for r in rows])} s (worst {worst([r['voice_start'] for r in rows])}) "
            f"| {median([r['voice_end_after_end'] for r in rows])} s "
            f"| {median([r['cer'] * 100 for r in rows])}% | {ok('order_caption')} | {ok('order_voice')} | {ok('meaning')} |"
        )
    return "\n".join(lines)


async def main():
    jobs = [(*clip, name, noise, path) for path in PATHS for name, noise in NOISES for clip in CLIPS]
    gate = asyncio.Semaphore(PARALLEL)

    async def limited(job):
        async with gate:
            try:
                return await run(*job)
            except Exception as error:  # one failed condition is reported, not fatal to the whole run
                print(f"{job[1]} {job[-3]} {job[-1]}: {type(error).__name__} {error}", file=sys.stderr)
                return None

    results = [r for r in await asyncio.gather(*(limited(job) for job in jobs)) if r]
    report = [f"# Dual-session latency under noise\n\nCaptions: `{CAPTION_MODEL}`. Voice translation: `{VOICE_MODEL}`. "
              f"{len(results)} of {len(jobs)} runs completed. Times are medians across English, Hindi, Kannada and "
              "Telugu, measured from the start of speech, with the worst case in brackets.\n", table(results),
              "\n\n## Every run\n", "| Path | Language | Noise | Caption | Translation |", "|---|---|---|---|---|"]
    report += [f"| {r['path']} | {r['language']} | {r['noise']} | {r['caption']} | {r['translation']} |" for r in results]
    out = HERE / "results" / "latency.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(report) + "\n")
    print(table(results))


if __name__ == "__main__":
    asyncio.run(main())
