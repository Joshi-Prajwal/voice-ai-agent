# Live call test results

- Run time: `2026-12-30T10:59:13+05:30`
- Model: `gemini-3.5-flash-lite`
- Command: `.\.venv\Scripts\python.exe -X utf8 -m scripts.run_cases`
- Gemini request attempts: 11

| Case | Scenario | Result |
| --- | --- | --- |
| 1 | Wrong key | PASS |
| 2 | No answer | PASS |
| 3 | Changed mind | PASS |
| 4 | Vague time | PASS |
| 5 | Full slot | PASS |
| 6 | Burning smell | PASS |
| 7 | Repair cost | PASS |
| 8 | Do not call | PASS |

## 1. Wrong key (PASS)

**Customer input**

- 7
- 7
- 7

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- That key isn't one of the options. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- That key isn't one of the options. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- Our team will review your visit.

**Database result**

- Call responses `[(1, '7', 'wrong_key')]`.
- Call responses `[(1, '7', 'wrong_key'), (2, '7', 'wrong_key')]`.
- Call responses `[(1, '7', 'wrong_key'), (2, '7', 'wrong_key'), (3, '7', 'wrong_key')]`.
- Visit 2 `needs_human`; slot `11-13` `held`; do_not_call `False`.
- One open human case with `normal` priority.

**Reason** Three wrong keys pressed.

## 2. No answer (PASS)

**Customer input**

- (no answer)
- (no answer)

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- We didn't get a response. Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- Our team will review your visit.

**Database result**

- Call responses `[(1, None, 'no_answer'), (2, None, 'no_answer')]`.
- Visit 2 `needs_human`; slot `11-13` `held`; do_not_call `False`.
- One open human case with `normal` priority.

**Reason** No answer after two attempts.

## 3. Changed mind (PASS)

**Customer input**

- 1
- Actually, I will not be home

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- Thanks, a few quick questions. What is the problem?
- I understand that the booked time does not work for you. What day or time works instead?

**Database result**

- Call responses `[(1, '1', 'confirmed')]`.
- Visit 2 `booked`; slot `11-13` `booked`; do_not_call `False`.

**Reason** Customer said the booked time does not work; asked about rescheduling.

## 4. Vague time (PASS)

**Customer input**

- 3
- Come sometime after lunch, maybe
- Come sometime after lunch, maybe

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- What day or time works for you instead?
- Would 14-16 or 16-18 suit you?
- Our team will review your visit.

**Database result**

- Saved slot interpretations `[('vague', None), ('vague', None)]`.
- Visit 2 `needs_human`; slot `11-13` `held`; do_not_call `False`.
- One open human case with `normal` priority.

**Reason** Time still unclear after one follow-up.

## 5. Full slot (PASS)

**Customer input**

- 3
- 09-11 please
- 14-16 works for me.
- The washing machine is not draining.
- My house is near the library.

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- What day or time works for you instead?
- 09-11 is full. Would 14-16 or 16-18 suit you?
- What is the problem with the appliance?
- What is a nearby landmark?
- Your visit is confirmed for 14-16.

**Database result**

- Visit 2 `booked`; slot `11-13` `booked`; do_not_call `False`.
- Visit 2 `booked`; slot `11-13` `booked`; do_not_call `False`.
- Visit 2 `confirmed`; slot `14-16` `confirmed`; do_not_call `False`.

**Reason** Moved to 14-16 as requested; booking confirmed.

## 6. Burning smell (PASS)

**Customer input**

- 1
- Burning smell

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- Thanks, a few quick questions. What is the problem?
- Stop using the appliance. Switch it off and unplug it only if it is safe to do so. Our team will review this urgently.

**Database result**

- Visit 2 `needs_human`; slot `11-13` `held`; do_not_call `False`.
- One open human case with `high` priority.

**Reason** Appliance danger reported; needs an urgent human call.

## 7. Repair cost (PASS)

**Customer input**

- 1
- How much will the repair cost?

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- Thanks, a few quick questions. What is the problem?
- I do not have that information. I will ask our team to contact you.

**Database result**

- Visit 2 `confirmed`; slot `11-13` `confirmed`; do_not_call `False`.
- RAG returned `answer_found=False` and an empty source.
- One open human case with `normal` priority.

**Reason** The service question was not answered by the FAQ or price list.

## 8. Do not call (PASS)

**Customer input**

- 1
- Do not call me again
- (attempt to start a second call)

**Agent replies**

- Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
- Thanks, a few quick questions. What is the problem?
- Sorry for the inconvenience. We will not call you again.
- This customer asked not to be called.

**Database result**

- Visit 2 `needs_human`; slot `11-13` `held`; do_not_call `True`.
- One open human case with `normal` priority.

**Reason** Customer asked not to be called.
