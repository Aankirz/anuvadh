"""Speed and cost of each call, measured on the live audio path and summed up for Insights."""
import statistics
import time

# Gemini bills audio at 25 tokens a second. Prices are the Gemini Live API list prices per million tokens
# (Vertex AI pricing page, 2026-12-06); the transcribe and translate previews list no prices of their own.
AUDIO_TOKENS_PER_SECOND = 25
USD_PER_MILLION_AUDIO_IN = 3.0
USD_PER_MILLION_AUDIO_OUT = 12.0
# ponytail: caption text and Flash Lite turn translations cost well under 1% of the audio, so they are left out.
TRANSLATED_BYTES_PER_SECOND = 24000 * 2  # Live Translate speaks 16-bit mono PCM at 24 kHz
MAX_SAMPLES = 200
# New words only start a voice timing once the translated voice has been quiet this long; otherwise every caption
# word during ongoing translated speech counted as a new start (0.1 s samples on production, 2026-12-06).
QUIET_SECONDS = 1.0
TIMINGS = ("phrase_saved", "voice_start")


class Meter:
    """One side of a call: audio sent to Gemini, translated audio back, and how quickly each arrived."""

    def __init__(self, rate, clock=time.monotonic):
        self.rate, self.clock = rate, clock
        self.heard_seconds = self.spoken_seconds = 0.0
        self.samples = {name: [] for name in TIMINGS}
        self.speech_started = self.last_interim = None
        self.last_voice = float("-inf")

    def audio_in(self, chunk):
        self.heard_seconds += len(chunk) / (self.rate * 2)

    def interim(self):
        now = self.clock()
        if self.speech_started is None and now - self.last_voice >= QUIET_SECONDS:
            self.speech_started = now
        self.last_interim = now

    def phrase(self):
        """A finished phrase was saved: how long after the last word appeared on screen."""
        if self.last_interim is not None:
            self.samples["phrase_saved"].append(round(self.clock() - self.last_interim, 2))
        self.last_interim = None

    def audio_out(self, chunk):
        """Translated speech arrived: the first chunk after new words measures how far the voice lags them."""
        self.spoken_seconds += len(chunk) / TRANSLATED_BYTES_PER_SECOND
        self.last_voice = self.clock()
        if self.speech_started is not None:
            self.samples["voice_start"].append(round(self.clock() - self.speech_started, 2))
            self.speech_started = None

    def report(self, translated):
        return {
            "caption_seconds": round(self.heard_seconds, 1),
            "voice_in_seconds": round(self.heard_seconds if translated else 0.0, 1),
            "voice_out_seconds": round(self.spoken_seconds, 1),
            **self.samples,
        }


def add_usage(session, report):
    """Add one side's report to the call (sides and reconnects add up)."""
    usage = session.setdefault("usage", {})
    for key, value in report.items():
        if isinstance(value, list):
            usage[key] = (usage.get(key, []) + value)[-MAX_SAMPLES:]
        else:
            usage[key] = round(usage.get(key, 0.0) + value, 1)
    return usage


def cost_usd(usage):
    audio_in = usage.get("caption_seconds", 0) + usage.get("voice_in_seconds", 0)
    audio_out = usage.get("voice_out_seconds", 0)
    tokens = AUDIO_TOKENS_PER_SECOND / 1_000_000
    return audio_in * tokens * USD_PER_MILLION_AUDIO_IN + audio_out * tokens * USD_PER_MILLION_AUDIO_OUT


def spread(values):
    if not values:
        return None
    ordered = sorted(values)
    return {"median": round(statistics.median(ordered), 1), "slowest": round(ordered[-1], 1), "count": len(ordered)}


def performance(calls):
    """Typical and slowest timings over every phrase, and the estimated Gemini cost per call and per minute."""
    measured = [call["usage"] for call in calls if call.get("usage")]
    costs = [cost_usd(usage) for usage in measured]
    timed = [call for call in calls if call.get("usage") and call.get("duration_seconds")]
    minutes = sum(call["duration_seconds"] for call in timed) / 60
    timed_cost = sum(cost_usd(call["usage"]) for call in timed)
    return {
        **{name: spread([value for usage in measured for value in usage.get(name, [])]) for name in TIMINGS},
        "cost": {
            "calls": len(costs),
            "per_call_usd": round(sum(costs) / len(costs), 4) if costs else None,
            "per_minute_usd": round(timed_cost / minutes, 4) if minutes else None,
        },
    }
