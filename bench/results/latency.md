# Dual-session latency under noise

Captions: `gemini-3.5-transcribe-live`. Voice translation: `gemini-3.5-live-translate-preview`. 56 of 56 runs completed. Times are medians across English, Hindi, Kannada and Telugu, measured from the start of speech, with the worst case in brackets.

### raw microphone

| Noise | First caption word | Phrase saved after speech ends | Translated voice starts | Translated voice ends after speech | Caption error (CER) | Order no. in caption | Order no. in translation | Meaning kept |
|---|---|---|---|---|---|---|---|---|
| clean | 1.4 s (worst 1.6) | 1.8 s (worst 2.0) | 4.3 s (worst 4.5) | 9.1 s | 20.7% | 4/4 | 3/4 | 4/4 |
| call-center 10 dB | 0.1 s (worst 0.4) | 1.7 s (worst 2.3) | 2.8 s (worst 3.0) | 9.1 s | 0.0% | 4/4 | 1/4 | 4/4 |
| call-center 5 dB | -0.5 s (worst -0.5) | 1.7 s (worst 2.4) | 1.5 s (worst 1.7) | 9.3 s | 23.3% | 4/4 | 1/4 | 3/4 |
| call-center 0 dB | -0.4 s (worst -0.4) | 1.4 s (worst 1.6) | 1.6 s (worst 1.9) | 9.2 s | 48.0% | 4/4 | 1/4 | 2/4 |
| street 10 dB | 3.2 s (worst 4.0) | 1.6 s (worst 2.2) | 1.6 s (worst 1.8) | 9.1 s | 17.8% | 3/4 | 4/4 | 4/4 |
| street 5 dB | 6.0 s (worst 8.5) | 2.0 s (worst 2.2) | 1.8 s (worst 2.3) | 9.2 s | 62.1% | 1/4 | 3/4 | 4/4 |
| street 0 dB | 7.0 s (worst 7.9) | 1.6 s (worst 1.8) | 1.6 s (worst 1.8) | 9.1 s | 85.8% | 1/4 | 1/4 | 4/4 |

### browser path

| Noise | First caption word | Phrase saved after speech ends | Translated voice starts | Translated voice ends after speech | Caption error (CER) | Order no. in caption | Order no. in translation | Meaning kept |
|---|---|---|---|---|---|---|---|---|
| clean | 1.1 s (worst 1.3) | 2.0 s (worst 2.2) | 3.4 s (worst 3.5) | 9.3 s | 10.6% | 4/4 | 4/4 | 4/4 |
| call-center 10 dB | -0.4 s (worst -0.4) | 2.0 s (worst 2.4) | 1.8 s (worst 2.2) | 9.2 s | 19.0% | 4/4 | 3/4 | 4/4 |
| call-center 5 dB | -0.4 s (worst -0.4) | 2.0 s (worst 2.7) | 1.8 s (worst 2.7) | 9.3 s | 6.1% | 4/4 | 3/4 | 3/4 |
| call-center 0 dB | -0.5 s (worst -0.5) | 1.5 s (worst 1.8) | 1.8 s (worst 2.3) | 9.5 s | 59.5% | 4/4 | 1/4 | 2/4 |
| street 10 dB | 1.2 s (worst 1.2) | 1.8 s (worst 2.5) | 3.5 s (worst 4.4) | 9.3 s | 15.9% | 4/4 | 4/4 | 4/4 |
| street 5 dB | 1.4 s (worst 1.5) | 1.9 s (worst 2.9) | 3.6 s (worst 3.8) | 9.5 s | 17.0% | 4/4 | 4/4 | 4/4 |
| street 0 dB | 1.1 s (worst 1.8) | 1.6 s (worst 2.4) | 1.6 s (worst 3.4) | 9.2 s | 1.2% | 4/4 | 2/4 | 4/4 |


## Every run

| Path | Language | Noise | Caption | Translation |
|---|---|---|---|---|
| raw microphone | en-IN | clean | Hi, my order QB-4410 never arrived. The app says delivered but I didn't get anything. I want a refund please. | नमस्ते, ऑर्डर 4410 कभी नहीं आया। ऐप में डिलीवर दिखा रहा है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| raw microphone | hi-IN | clean | मेरा order QB-3107 नहीं आया। ऐप में delivered दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | Mr. 3107, it didn't arrive. It shows as delivered. I need a refund. Let me speak to a supervisor. |
| raw microphone | kn-IN | clean | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | Yeah, one thousand forty-two hasn't been delivered in the app, but it's showing it's delivered, I want my money back. |
| raw microphone | te-IN | clean | నా order QB-2048 రాలేదు. ఈ app లో delivery అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | 2048 didn't arrive, but the app says it was delivered, I need a refund. |
| raw microphone | en-IN | call-center 10 dB | Hi, my order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | Q B 4400 और 10 कभी नहीं आया। ऐप में दिखा रहा है कि डिलीवर हो गया, लेकिन मुझे कुछ नहीं मिला। मुझे पैसे वापस चाहिए। |
| raw microphone | hi-IN | call-center 10 dB | मेरा order QB-3107 नहीं आया। ऐप में delivered दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | Hello. My order number 1107 hasn't arrived. It shows as delivered in the app. I want a refund. I need to speak to a supervisor. |
| raw microphone | kn-IN | call-center 10 dB | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | Hello. My order number 42 hasn't arrived, but it shows as delivered in the app. I need a refund. |
| raw microphone | te-IN | call-center 10 dB | నా ఆర్డర్ QB-2048 రాలేదు. యాప్‌లో డెలివరీ అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | Thank you for your order, the order number is QB-2048, and you guys haven't delivered it yet. I need a refund. |
| raw microphone | en-IN | call-center 5 dB | Hi, my order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | धन्यवाद मेरे ऑर्डर QB44 10 के लिए कॉल करने के लिए। ऐप में दिखा रहा है कि डिलीवर हो गया है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| raw microphone | hi-IN | call-center 5 dB | मेरा order QB-3107 नहीं आया। ऐप में delivered दिख रहा है। मुझे पैसे वापस चाहिए, supervisor से बात कराओ। | Thank you for My order was 3000 607 not received. It shows delivered in the app. I need a refund, I want to talk to a supervisor. |
| raw microphone | kn-IN | call-center 5 dB | ನಮ-ಸ್ಕಾರ, ನಿಮ್ಮ QuickBite ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | The other one is Savitri Nandini Renu Bandi, you said the delivery has arrived, so I need my money back. |
| raw microphone | te-IN | call-center 5 dB | నమస్కారం, నా ఆర్డర్ QB-2048 రాలేదు. మీ యాప్‌లో డెలివరీ అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | That's why it was 40 minutes late both times and the delivery didn't happen so I had to call. |
| raw microphone | en-IN | call-center 0 dB | Thank you for calling QuickBite. I can see your order QB-4410 never arrived. The app says delivered, but I didn't receive it. I didn't get anything. I want a refund, please. | धन्यवाद कॉल करने के लिए। QB-4410. 400 कभी नहीं आया। ऐप में डिलीवर दिखा रहा है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| raw microphone | hi-IN | call-center 0 dB | नमस्कार, मेरा ऑर्डर QB-3107 नहीं आया है। ऐप में 'डिलीवर' दिख रहा है। पैसे वापस चाहिए। supervisor से बात कराओ। | Thank you for my order 3000 didn't arrive. The app shows it's delivered. I want my money back. I want to talk to a supervisor. Okay, it will be taken care of. Okay, it will be taken care of. I'm |
| raw microphone | kn-IN | call-center 0 dB | ನಮ-ಸ್ಕಾರ, ನನ್ನ ಆರ್ಡರ್ QB-1042 ಇನ್ನೂ ಬಂದಿಲ್ಲ, ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | Thank you for calling. So, it's closed when you called? Did the delivery come inside? Then you sent it back? Yes, yes. Yes. Yes. |
| raw microphone | te-IN | call-center 0 dB | నమస్కారం, నా ఆర్డర్ QB-2048 ఇంకా రాలేదు. | So I didn't I didn't you guys are giving so so so so So so so so |
| raw microphone | en-IN | street 10 dB | Order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | नमस्ते। मेरा ऑर्डर QB4410 था जो कभी नहीं आया। ऐप में डिलीवर दिखाया जा रहा है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| raw microphone | hi-IN | street 10 dB | QB-3107 नहीं आया। ऐप में डिलीवर्ड दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | My order was 3107 not delivered. It shows as delivered in the app. I want my money back. I need to speak to a supervisor. |
| raw microphone | kn-IN | street 10 dB | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | No, no, the order QB-1042 hasn't been delivered to you yet, but it's showing that it has been, I want my money back. |
| raw microphone | te-IN | street 10 dB | నా యాpp లో డెలివరీ అయిందని చూపిస్తోంది, నాకు డబ్బు తిరిగి కావాలి. | Now, and QuickBite 2048 hasn't arrived yet, but it shows as delivered in the app. I need my money back. |
| raw microphone | en-IN | street 5 dB | My order QB-4410. The app says delivered but I didn't get anything. I want a refund please. | नमस्ते। मेरा ऑर्डर QB 44 10 कभी नहीं आया। ऐप में डिलीवर दिखा रहा है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| raw microphone | hi-IN | street 5 dB | ऐप में ऑर्डर डिलीवर दिख रहा है। मुझे पैसे वापस चाहिए। सुपरवाइजर से बात कराओ। | That means 3000 107 didn't come. It shows as delivered. I need my money back. Let me talk to a supervisor. |
| raw microphone | kn-IN | street 5 dB | ನನಗೆ refund ಬೇಕu. | No, why is the order 1042 not closed? You said it was delivered, but it's showing that I need a refund. |
| raw microphone | te-IN | street 5 dB | బాલી. | My order number is QB-2048, it hasn't been delivered, but the app says it has. I want my money back. |
| raw microphone | en-IN | street 0 dB | My order QB-4410. and ten never arrived. But I didn't get anything. I want a refund, please. | नमस्ते। मेरा ऑर्डर QB-4410 था जो कभी नहीं आया। ऐप में दिखा रहा है कि डिलीवर हो गया है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| raw microphone | hi-IN | street 0 dB | पैसे वापस चाहिए। supervisor से बात कराओ। | My order was 1100 60, it didn't arrive. The app shows it's delivered. I want my money back. I need to talk to a supervisor. |
| raw microphone | kn-IN | street 0 dB |  | Why is my Aadhaar 1000 42 not showing up in the app, it says it's delivered. I need my money back. |
| raw microphone | te-IN | street 0 dB | బావాలి. | Ma'am, why did you fill the order twice? You're putting it in twice, are you guys delivering or not? I need my money back. |
| browser path | en-IN | clean | Hi, my order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | नमस्ते। मेरा ऑर्डर QB-4410 कभी नहीं पहुँचा। ऐप कह रहा है कि डिलीवर हो गया, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| browser path | hi-IN | clean | मेरा ऑर्डर QB-3107 नहीं आया। ऐप में डिलीवर दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | My order QB-3107 is not here. It shows as delivered in the app. I need a refund. Let me talk to a supervisor. |
| browser path | kn-IN | clean | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | My order QB 1042 hasn't arrived, it shows as delivered in the app, but I need a refund. |
| browser path | te-IN | clean | నా order QB-2048 రాలేదు. యాప్‌లో delivery అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | My order QB 2048 hasn't arrived. I see it says delivered in the app. I need a refund. |
| browser path | en-IN | call-center 10 dB | Hi, my order QB-4410 never arrived. The app says delivered but I didn't get anything. I want a refund please. | नमस्ते, मेरा ऑर्डर QB 4410 कभी नहीं आया। ऐप में दिखा रहा है कि डिलीवर हो गया, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| browser path | hi-IN | call-center 10 dB | मेरा order QB-3107 नहीं आया। ऐप में delivered दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | Thank you for my order, it's 3107 hasn't arrived. It shows as delivered in the app. I need a refund. I want to speak to a supervisor. |
| browser path | kn-IN | call-center 10 dB | ನನ್ನ ಆರ್der QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | Thank you for ordering QB 1042 hasn't arrived yet in the app, but it says it's been delivered, I want a refund. |
| browser path | te-IN | call-center 10 dB | నా order QB-2048 రాలేదు. యాప్ లో delivery అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | Thank you for calling. Sir, right now it hasn't been delivered, it's showing as delivered. I need a refund. |
| browser path | en-IN | call-center 5 dB | Hi, my order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | धन्यवाद कॉल करने के लिए QB-4410. कभी नहीं आया। ऐप में डिलीवर दिखा रहा है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| browser path | hi-IN | call-center 5 dB | मेरा order QB-3107 नहीं आया। App में delivered दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | Thank you for ordering, it'll be 3107 not here. It shows delivered in the app. I need my money back. So, I need to speak to a supervisor. |
| browser path | kn-IN | call-center 5 dB | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | Thank you for the order cube, that's also a number, but you haven't delivered it yet, so I'm calling to get my money back. |
| browser path | te-IN | call-center 5 dB | నమస్కారం, నా ఆర్డర్ QB-2048 రాలేదు. యాప్‌లో డెలివరీ అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | Thank you for now ordering QB-2048 not delivered yet, so I need to now have it. |
| browser path | en-IN | call-center 0 dB | Thank you for calling QuickBite. I can see your order QB-4410 never arrived. The app says delivery, but I didn't get anything. I'll get a refund please. | धन्यवाद मेरे ऑर्डर के लिए। QB-4410. 410. पहले ही डिलीवर हो गया। वो कह रहा है कि डिलीवर हो गया, लेकिन मुझे कुछ नहीं मिला। तो मुझे रिफंड चाहिए, कृपया। ठीक है। मुझे देखने दीजिए। मुझे माफ करना, |
| browser path | hi-IN | call-center 0 dB | नमस्कार, मेरा ऑर्डर QB-3107 नहीं आया। ऐप में डिलीवर दिखा रहा है। मुझे पैसे वापस चाहिए और सुपरवाइजर से बात कराओ। | Thank you for my order of 1000 rupees not arriving. It shows delivered in the app. I want my money back. I want to talk to a supervisor. Yes, it will be done. I will tell you. I'm telling |
| browser path | kn-IN | call-center 0 dB | ನಮ नमस्कार, ನಿಮ್ಮ ಆರ್ಡರ್ ಬಗ್ಗೆ ಮಾತನಾಡಲು ನಾನು ಬಯಸುತ್ತೇನೆ. ನನ್ನ ಆರ್ಡರ್ QB-1042 ಇನ್ನೂ ಬಂದಿಲ್ಲ, ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | Thank you for calling. Tell me how I can help you. Tell me, what's the problem? I want to return the food. |
| browser path | te-IN | call-center 0 dB | నమస్కారం, మీ ఆర్డర్ QB-2048 గురించి మాట్లాడడానికి నేను వేచి ఉన్నాను. | Thank you for calling QuickBite. How can I help you? I mean, I placed an order and it's not here yet. Yes, absolutely. Let me check. |
| browser path | en-IN | street 10 dB | Hi, my order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | नमस्ते, मेरा ऑर्डर QB 4410 कभी नहीं आया। ऐप में डिलीवर दिखा रहा है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| browser path | hi-IN | street 10 dB | मेरा order QB-3107 नहीं आया। ऐप में delivered दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | minus 3107 didn't arrive. It shows delivered in the app. I need a refund. I want to talk to a supervisor. |
| browser path | kn-IN | street 10 dB | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | My order QB 1042 hasn't arrived yet, but the app says it's been delivered. I need my money back. |
| browser path | te-IN | street 10 dB | నా order QB-2048 రాలేదు. యాప్ లో delivery అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | My order QB 2048 hasn't arrived, but the app says it's delivered, but I need a refund. |
| browser path | en-IN | street 5 dB | My order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | नमस्ते। मेरा ऑर्डर QB-4410 अभी तक नहीं आया है। ऐप में डिलीवर दिखा रहा है, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| browser path | hi-IN | street 5 dB | मेरा order QB-3107 नहीं आया। App में delivered दिख रहा है। मुझे पैसे वापस चाहिए। supervisor से बात कराओ। | My order was for 3,107 rupees, not delivered. It shows delivered in the app. I want my money back. Put me on with a supervisor. |
| browser path | kn-IN | street 5 dB | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | My order QB 1042 hasn't arrived yet, it shows as delivered in the app, I need a refund. |
| browser path | te-IN | street 5 dB | నా order QB-2048 రాలేదు. యాప్ లో delivery అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | My order QB 2048 hasn't arrived. The app says it's been delivered. I need a refund. |
| browser path | en-IN | street 0 dB | My order QB-4410 never arrived. The app says delivered, but I didn't get anything. I want a refund, please. | नमस्ते। मेरा ऑर्डर QB-4410 कभी नहीं आया। ऐप में दिखा रहा है कि डिलीवर हो गया, लेकिन मुझे कुछ नहीं मिला। मुझे रिफंड चाहिए, कृपया। |
| browser path | hi-IN | street 0 dB | मेरा ऑर्डर QB-3107 नहीं आया। ऐप में डिलीवर्ड दिख रहा है। मुझे पैसे वापस चाहिए। सुपरवाइजर से बात कराओ। | My order is minus 3000 107. It shows delivered in the app. I want a refund, let me talk to a supervisor. |
| browser path | kn-IN | street 0 dB | ನನ್ನ ಆರ್ಡರ್ QB-1042 ಬಂದಿಲ್ಲ. ಆಪ್‌ನಲ್ಲಿ ಡೆಲಿವರಿ ಆಗಿದೆ ಅಂತ ತೋರಿಸುತ್ತಿದೆ. ನನಗೆ ಹಣ ವಾಪಸ್ ಬೇಕು. | Thank you for the order. It was canceled and the number you gave me is for the delivery, so I need my money back. |
| browser path | te-IN | street 0 dB | నా order QB-2048 రాలేదు. యాప్ లో delivery అయిందని చూపిస్తోంది. నాకు డబ్బు తిరిగి కావాలి. | Now, the tube is full, 2048 is not delivered, so I need my money back. |
