# PII masking accuracy

54 labelled support-call lines (English, Hinglish, Hindi, Kannada, Telugu) in `tests/data/pii_cases.json`; produced by `python bench/pii_accuracy.py`.

Recall = labelled PII spans fully hidden. Precision = hidden words that really were PII. Kept = order numbers, amounts, times, restaurant names and policy text left word for word.

Read with care: the set is small (one miss moves recall about 2 points), the lines were written for this test, and DLP's name rules (cue words, restaurant words) were tuned on these same lines, so the DLP-only numbers are optimistic. The Gemini prompt was not tuned. Real calls are captions of speech, so a name or number the caption got wrong may slip through.

| Type | Spans | regex recall | dlp + regex recall | dlp + gemini + regex, run 1 recall | dlp + gemini + regex, run 2 recall | dlp + gemini + regex, run 3 recall |
|---|---|---|---|---|---|---|
| AADHAAR | 3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| ADDRESS | 6 | 0/6 | 3/6 | 6/6 | 6/6 | 6/6 |
| BANK_ACCOUNT | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| CARD | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| EMAIL | 5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| NAME | 10 | 0/10 | 10/10 | 10/10 | 10/10 | 10/10 |
| PAN | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| PHONE | 13 | 13/13 | 13/13 | 13/13 | 13/13 | 13/13 |
| UPI | 5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |

Precision by mask: words hidden under each mask that really were PII.

| Mask | regex precision | dlp + regex precision | dlp + gemini + regex, run 1 precision | dlp + gemini + regex, run 2 precision | dlp + gemini + regex, run 3 precision |
|---|---|---|---|---|---|
| CREDIT_CARD_NUMBER | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 |
| EMAIL_ADDRESS | 5/5 | 4/4 | 5/5 | 5/5 | 5/5 |
| FINANCIAL_ACCOUNT_NUMBER | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| INDIA_AADHAAR_INDIVIDUAL | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 |
| INDIA_PAN_INDIVIDUAL | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |
| PERSON_NAME | - | 17/25 | 15/18 | 15/15 | 15/15 |
| PHONE_NUMBER | 34/34 | 34/34 | 34/34 | 34/34 | 34/34 |
| STREET_ADDRESS | - | 15/17 | 33/33 | 33/33 | 33/33 |
| UPI_ID | 5/5 | 4/4 | 5/5 | 5/5 | 5/5 |

| Masker | Recall | Precision | Kept | Time for all lines |
|---|---|---|---|---|
| regex | 64% | 100% | 100% | 0.00 s |
| dlp + regex | 93% | 90% | 96% | 0.86 s |
| dlp + gemini + regex, run 1 | 100% | 97% | 99% | 2.71 s |
| dlp + gemini + regex, run 2 | 100% | 100% | 100% | 2.43 s |
| dlp + gemini + regex, run 3 | 100% | 100% | 100% | 2.28 s |

## regex: misses and wrong masks

- missed NAME in `en-04`
- missed NAME in `en-04`
- missed ADDRESS in `en-05`
- missed NAME in `en-12`
- missed ADDRESS in `en-20`
- missed NAME in `en-21`
- missed NAME in `en-22`
- missed NAME in `hinglish-01`
- missed ADDRESS in `hinglish-04`
- missed NAME in `hinglish-08`
- missed NAME in `hi-01`
- missed ADDRESS in `hi-05`
- missed NAME in `kn-01`
- missed ADDRESS in `kn-04`
- missed NAME in `te-01`
- missed ADDRESS in `te-04`

## dlp + regex: misses and wrong masks

- missed ADDRESS in `en-20`
- missed ADDRESS in `kn-04`
- missed ADDRESS in `te-04`
- wrongly hid `rider` as PERSON_NAME
- wrongly hid `Mr.` as PERSON_NAME
- wrongly hid `banta` as PERSON_NAME
- wrongly hid `hai.` as PERSON_NAME
- wrongly hid `bol` as PERSON_NAME
- wrongly hid `raha` as PERSON_NAME
- wrongly hid `hoon,` as PERSON_NAME
- wrongly hid `रिफंड` as PERSON_NAME
- wrongly hid `पता` as STREET_ADDRESS
- wrongly hid `है` as STREET_ADDRESS
- lost must-keep `bol raha hoon` in `hinglish-08`
- lost must-keep `रिफंड` in `hi-04`
- lost must-keep `पता है` in `hi-05`

## dlp + gemini + regex, run 1: misses and wrong masks

- no missed spans
- wrongly hid `Sharma` as PERSON_NAME
- wrongly hid `Ji` as PERSON_NAME
- wrongly hid `Mr.` as PERSON_NAME
- lost must-keep `Sharma Ji Ka Dhaba` in `en-16`

## dlp + gemini + regex, run 2: misses and wrong masks

- no missed spans

## dlp + gemini + regex, run 3: misses and wrong masks

- no missed spans
