# AI and cost audit

**Verdict:** the design is right. Rules do most of the work, every AI skill works without AI, and all model calls pass one privacy gateway. The evidence is thin: no real model has ever been evaluated, and every rupee figure uses made-up prices.

No paid or external model call was made in this audit.

## What kind of number is this?

| Figure | Value | Kind |
|---|---|---|
| Steps with no human touch, 37 seeded candidates | 98.75% | Measured, on simulated systems and supplied document text |
| Model calls per onboarding | 1.26 | Measured with the mock model |
| Tokens per onboarding | 191 in, 20 out | Measured with the mock model |
| Model cost per onboarding | ₹0.0025 | **Mock price.** Not a real cost |
| Local demo: completed runs, automation, straight-through, escalation | 31, 92.6%, 48.4%, 38.7% | Measured on 1 January 2027. Includes test activity, and false completions are not removed |
| Hosting | ₹2,160 a month | Assumed in `config/infra_costs.yaml` |
| Monthly projection | None | Volumes are empty |
| Hosted Gemini prices | In `config/models.yaml` | Configured, not checked against the provider |
| Cost of a person's time and of an error | ₹50 and ₹1,000 | Assumed in `config/app.yaml` |

**Illustration only, not a forecast:** at the configured Gemini Flash-Lite prices (₹0.009 in and ₹0.035 out per 1,000 tokens), 191 tokens in and 20 out cost about ₹0.0024. Hosting would dominate: at 100 onboardings a month it adds ₹21.60 each. Real token counts will differ.

## Each skill

All skills use the configured tiers: the offline mock locally, and Gemini on the hosted demo. Temperature is 0. Every output is checked against a schema, with one repair attempt. Cost is recorded per call.

| Skill and purpose | Input and personal data | Masking | Prompt, output limit | Without AI | Confidence and failure | Evaluation evidence | Verdict |
|---|---|---|---|---|---|---|---|
| `intake`: sort a message | The message as typed | Patterns. **Names are not masked** | v2, 80 | Keyword table | 0.67; two of three samples must agree. Otherwise to HR | 164 examples, mock: 68.3% accepted, 0.9% wrong. Tests keywords only | Keep. Keywords first is right |
| `helpdesk`: answer policy questions | Question and policy text | Patterns. **Names are not masked** | v1, 200 | Quotes the passage | Floor 0.5. Otherwise to HR | 60 examples: **9.1% wrong passage**. No floor meets the 2% limit | Keep, and fix retrieval first |
| `document_extractor`: read fields | Document text | Identifiers masked. **The name is not** | v1, 200 | Patterns and checks | 0.8. Otherwise to HR | 100 examples, mock: 66% accepted, 0% wrong | Keep. Needs OCR (O1) |
| `exception_analyst`: explain a problem | Reason, field names and options | Patterns; expects facts, not personal data | v1, 200 | Template | Advice only | None | Optional. A template may be enough |
| `comms_drafter`: write messages | Name, role and dates | Known names masked | v1, 150 | Template | Falls back to the template | None | **Unnecessary by default.** It rewords a finished template on every run |
| `resume_reader`: read a resume | Resume without identity | Name and contact details removed first | v1, 1,200 | Simple parser | Missing values stay empty | No labelled set | Keep, and evaluate |
| `requirement_matcher`: match needs to evidence | Job needs and resume facts | As above | v1, 600 | Word matching | A person always decides | No labelled set | Keep, and evaluate for fairness |

Scores, dates, eligibility, settlement and routing are code. That fits "using an LLM where a rule would do counts against you".

## Findings

| # | Finding | Kind | Action |
|---|---|---|---|
| 1 | No real model has been evaluated, yet the hosted demo is set to use Gemini | Code review | Evaluate on the synthetic sets, or run the demo offline and say so |
| 2 | The routing thresholds are not justified for a real model. The report says so itself | Code review | Re-run with the chosen model |
| 3 | The published intake figures are out of date (150 examples, 62.0%) | Observed, C9 | Regenerate in CI (N22) |
| 4 | Ask Relay uses the wrong passage too often | Observed, mock | Better passages and a "which topic?" follow-up before any bigger model |
| 5 | A name typed in chat or printed on a document can reach the provider | Code review | Mask names known to Relay, then a local name detector (N21) |
| 6 | No spending limit or timeout is set on the router | Code review | Daily limit that falls back to the offline path |
| 7 | Policy answers come from the shipped file, not the active policy | Code review | N18 |
| 8 | The screen doesn't always show whether an answer came from AI or a template | Inferred | Label it |
| 9 | Changing provider is configuration only | Code review | Show it live |
| 10 | The evaluation sets were written by the same team as the skills | Code review | Ask someone else to write a small held-out set |

## What to measure

| Measure | How | Today |
|---|---|---|
| **Verified completion** | Share of runs whose declared outcomes were read back as true | Missing |
| **False completion** | Runs marked complete whose outcome is untrue | Missing. This audit found six kinds |
| Cost per completed workflow | Model cost plus a share of hosting, over **verified** runs only | Model cost only |
| Retry cost | Cost events on attempts after the first | Recorded, not reported |
| Automation rate | Steps with no human touch, over verified runs | Includes false completions |
| Escalation rate | Runs with an exception task | Works. Misses exceptions that never opened a task |
| Cycle time | Working hours, with waiting on people shown apart | Works |
| Fallback rate | Calls that used the offline path or second tier | Not reported |
| Extraction accuracy | Field by field on a labelled set | Mock only |
| Policy answer accuracy | Right passage and right answer, on a held-out set | Passage only |
| Monthly projection | Volume × cost per run + hosting | Needs volumes |

## Reduce cost

1. Turn off rewording by default. It accounts for 34 of the 43 model calls in the seed run.
2. Use a template for problem summaries. That removes another 6.
3. Keep documents local: text first, then OCR, then a model only for failed fields.
4. Cache repeated policy answers by policy version.

The first two would leave 3 calls across 34 onboardings. Most onboardings would then need no model at all, which is a strong and honest cost story.
