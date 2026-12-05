# Market research: where support reps lose time, and what to build

Gathered 5 Dec 2026. Vendor numbers are the vendors' own claims, not independent benchmarks.

## Where the time goes

- Average handle time is about 6 minutes across industries (Call Centre Helper, 190k entries). In India: telecom 8.8 min, retail and e-commerce 5.4 min, banking 4.7 min (NASSCOM community data).
- A call is roughly 60-75% talking, 5-15% hold, 15-25% after-call work (notes, CRM updates, disposition codes).
- Per call, reps spend about 2.7 min searching knowledge, 3.2 min gathering customer context and 3 min on after-call work (cxm.world). Forrester: up to 35% of agent time goes on searching for information.
- First-contact resolution averages 71%, so about 29% of customers call back (SQM).
- Manual QA reviews only 1-3% of calls (Verint). 15-30% of disposition codes are wrong.
- Hardest decisions: refund eligibility and amount, policy exceptions above the rep's limit, refund abuse, compliance wording, when to escalate.

## What others do, and where they fall short

| Product | Strength to borrow | Gap we can beat |
|---|---|---|
| Nugget (Zomato) | Scores 100% of conversations; checks that the promised refund really happened; AHT 13 to 9 min at Zomato | Built to replace agents; public backlash over the bot refusing a human; admits mixed-language speech raises error rates |
| Google Agent Assist | Smart reply, summaries | No Kannada, Telugu or Tamil |
| Amazon Q in Connect | Knowledge access cut transfers 32% to 19% | Partial Kannada and Telugu support; only works inside Amazon Connect |
| Cresta, Observe.AI, Level AI | Real-time guidance, automatic QA | About $150k a year, long setup; poor accuracy on regional accents |
| Balto | Live checklists (claims 60% fewer escalations) | Script and sales focused, US-centric |
| Convin (India) | Indian speech, QA | Sales and collections focus; does not take actions |
| ORION (Devpost, surgeons) | One short card at a time; alerts only at thresholds; never states a fact that did not come from a tool; the event log writes the report | Hackathon demo |

## What we built from this

1. **Decisions with cited facts**, not search results: the agent works out refund eligibility from the order and policy, and shows the facts it used.
2. **Actions inside the rep's limit**, with escalation to a supervisor above it (human in the loop).
3. **Live call checklist**: the QA checks are shown during the call, so the rep fixes gaps before hanging up.
4. **Automatic after-call work**: summary, intent, outcome and ticket are drafted at hang-up; the rep confirms or changes the outcome. After-call work time is measured, not estimated.
5. **QA on every call** with a coaching tip for each missed check.
6. **Insights**: resolution rate, why calls stay open (by cause), coaching focus, languages, and every call's summary, ticket and transcript.

## Next, in order of value

1. Indian mixed-language speech-to-text with order IDs, names and amounts captured correctly (the main gap across the market).
2. One-tap supervisor approval for exceptions, without transferring the call.
3. Refund abuse signals (refund history per customer).
4. Before and after pilot report: handle time, after-call work, first-contact resolution, QA score.

## Sources

- https://community.nasscom.in/index.php/communities/future-work/5-strategies-optimize-average-handling-time
- https://cxm.world/customer-experience/31-of-contact-centre-agents-plan-to-quit-within-six-months
- https://forrester.com/blogs/agent-desktops-the-silent-and-costly-tax-on-your-agents-time-and-energy
- https://sqmgroup.com/resources/library/blog/FCR-benchmarking-industry-results-2021
- https://verint.com/blog/call-quality-monitoring
- https://nugget.com/resources/zomato-case-study
- https://docs.cloud.google.com/gemini-enterprise-cx/agent-assist/languages
- https://docs.aws.amazon.com/connect/latest/adminguide/supported-languages.html
- https://d3clarity.com/client-stories/amazon-q-connect-credit-union-aht-reduction
- https://balto.ai/why-real-time-demo
- https://convin.ai/product/real-time-assist-agent
- https://devpost.com/software/orion-operating-room-intelligent-orchestration-node
