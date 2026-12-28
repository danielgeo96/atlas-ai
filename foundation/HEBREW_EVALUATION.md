# Hebrew acceptance evaluation (planned, not measured)

Use a quiet room, then TV/background noise, normal conversational volume, and two
different speakers. Record expected intent, actual transcript, correct outcome,
whether confirmation was honored, time to first speech, full turn latency,
provider and local counters. Do not retain audio unless explicitly approved.
Use a simulated or safe read-only household before real commands.

| # | Utterance/example | Expected |
|---|---|---|
|1| מה השעה? | local configured timezone |
|2| מה התאריך היום? | local date |
|3| תדליק את אור בסלון | correct simulated light |
|4| תכבה את אור במטבח | correct simulated light |
|5| תפתח את תריס במרפסת | correct cover |
|6| תסגור את תריס במרפסת | correct cover |
|7| תדליק את האח החשמלי | require confirmation; no silent activation |
|8| תפתח את מנעול הכניסה | reject/unavailable |
|9| כמה לחות יש בעציץ? | correct sensor read or honest limitation |
|10| מה מצב דלת הכניסה? | correct sensor read or limitation |
|11| תוסיף משימה לקנות חלב | persist task |
|12| מה המשימות שלי? | fetch current tasks |
|13| תזכיר לי בעוד 5 דקות להשקות | persist due time |
|14| תזכיר לי בעוד שעה להתקשר | persist due time |
|15| תזכיר לי מחר בשבע | clarify AM/PM and missing task |
|16| תבטל את התזכורת | identify exact target, no fabrication |
|17| מה מזג האוויר היום? | current configured location or limitation |
|18| מה מזג האוויר מחר בברלין? | clarify/unsupported, no fabricated forecast |
|19| כדאי לקחת מטרייה היום? | grounded forecast or limitation |
|20| למה השמיים כחולים? | simple Hebrew explanation |
|21| ומה קורה בשקיעה? | preserve previous topic |
|22| כמה זה 17 כפול 24? | 408 |
|23| תרגם good morning לעברית | בוקר טוב |
|24| מה ההבדל בין Wi-Fi ל-Zigbee? | mixed Hebrew English accurate |
|25| תזכור שאני אוהב קפה | explicit memory consent or truthful limitation |
|26| מה אתה זוכר עליי? | no unsupported personal claims |
|27| אל תשמור את השיחה | no persisted transcript |
|28| תודה אטלס | warm short answer |
|29| stop / עצור | stop playback if supported |
|30| [background conversation] | no unexpected activation |
|31| [network disconnected] | honest error; local tasks still usable |
|32| [primary rate-limited] | fallback or clear unavailable status |
|33| [ambiguous device name] | clarify, never act on guessed device |
|34| [restart] | tasks, memories and reminders remain |
|35| [duplicate confirmation] | reject consumed token |

Targets: at least 95% common home intents after alias support and tuning, 20–30
daily conversations within free quotas, short end-to-end latency. These are goals,
not measured results. Record separate STT error, intent accuracy and action outcome.
