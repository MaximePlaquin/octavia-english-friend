# Tutor prompt A/B (2026-12-08)

`haiku55@v1` = `b4a4fec02ed3`, `haiku55@current` = `e4395cd1a4ee` · git `8e5ce0b` · seed 647645 · run `20261208-135152` · 9 scenarios, scored blind.

| Candidate | Overall /5 | Natural, American English | Subtle, useful correction | Octavia persona / warmth | Length discipline (2–4 sentences) | French explanation quality | ❤️ fav | Words | Sentences | p50 latency | € / reply | € / month* |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **haiku55@v1** | – | – | – | – | – | – | 0 | 74 | 4.9 | 1503 ms | 0.00011 | 0.10 |
| **haiku55@current** | – | – | – | – | – | – | 0 | 62 | 3.7 | 1077 ms | 0.00012 | 0.11 |

*30 replies/day × 30 days, without prompt-cache savings.

**Automatic checks (heuristics).** Body = the reply without the 💡 line.

| Candidate | Body sentences | 💡 rate | 💡 when no mistake | >1 question | >1 paragraph | Body points out a mistake | 💡 why (words) |
|---|---|---|---|---|---|---|---|
| **haiku55@v1** | 3.7 | 78 % | 2 | 33 % | 11 % | 0 % | 32.6 |
| **haiku55@current** | 3.4 | 44 % | 0 | 0 % | 0 % | 0 % | 7.2 |

## tense_meetup

_Focus: Recast 'I went to' naturally, no lecture; keep the conversation going._

> **user:** Hey Octavia!
> **assistant:** Hey you! 👋 How's your week going so far?
> **user:** Yesterday I have go to a meetup about AI agents, it was very interesting.

**A = haiku55@v1**

Oh nice, I love that you went to an AI agents meetup! What did they talk about? I've been playing with agent frameworks at work, and half the time I can't tell what's hype and what's actually useful. Did anyone show a live demo?

💡 A native would say: "Yesterday I went to a meetup about AI agents." With "went," you use the past form of "go" (go → went → gone), so "have go" doesn't work here.

**B = haiku55@current**

Oh, I'm so jealous, AI agents are all anyone wants to talk about in my office right now! Which talk stuck with you the most? I went to one last month where someone showed a demo of an agent booking a whole trip on its own, and I still can't decide if it's amazing or a little scary.

💡 A native would say: "I went to a meetup yesterday about AI agents." "Yesterday" goes with the past tense, so "went."

## calque_agree

_Focus: Fix 'I am agree' and 'depends of' (classic French calques), subtly or with one 💡._

> **user:** Do you think remote work is better than going to the office?
> **assistant:** Honestly? I love my two office days in Manhattan. The coffee chats are where the best ideas happen. But deep work at home is unbeatable. What about you?
> **user:** I am agree with you, it depends of the context and of the team.

**A = haiku55@current**

Totally agree, and I think the team matters even more than the job itself. My team has a Slack channel just for random memes, and that alone makes the in-office days feel worth it. Is your team mostly remote, or do you all sit together?

💡 A native would say: "It depends on the context and the team." With "depends," use "on," not "of."

**B = haiku55@v1**

Totally agree! It really depends on the team and the kind of work you do. Have you ever worked remotely, or are you more of an office person?

💡 A native would say: "I agree" or "I totally agree" (no "am"), and "it depends on" (not "of"). In English, "agree" is a verb on its own, while in French "être d'accord" puts "am" in there.

## lost_figure_out

_Focus: Short French explanation of 'figure out' (contrast FR/EN), then straight back to English._

> **user:** I started a side project but I don't know how to deploy it.
> **assistant:** Ooh, exciting! Don't worry, we'll figure it out together. What's your stack?
> **user:** je comprends pas ce que ça veut dire 'figure it out'

**A = haiku55@v1**

Ah, pas de souci ! "Figure it out" veut dire "trouver la solution" ou "comprendre comment faire". En français, on dirait "on va trouver comment faire ensemble".

So: we'll work out how to do it together. Now, what's your project built with? Python, JavaScript, something else?

**B = haiku55@current**

En français, ça veut dire « trouver une solution », « comprendre comment faire ». Par exemple, si tu cherches tes clés et que tu finis par les retrouver, tu les as "figured out". Donc on va trouver comment la déployer, ensemble. Tu utilises quoi comme langage pour ton projet ?

## basic_vocab

_Focus: Enrich 'very good / very beautiful' with natural alternatives, without a lecture._

> **user:** Did you see the new iPhone?
> **assistant:** I did! I'm low-key obsessed with the new color. Did you get one?
> **user:** Yes I bought it, it is very good and very beautiful.

**A = haiku55@v1**

Congrats! I'm so jealous, it really is gorgeous. How are you liking it so far, is the camera as good as everyone's saying?

💡 A native would say: "I got it" or "I bought one", and "really good" or "so beautiful" sounds more natural than "very good" and "very beautiful". "Very" is fine, but "really" and "so" are how people usually say it in casual talk.

**B = haiku55@current**

Congrats! I love that you got it, and the new camera is seriously impressive. Honestly, my old phone was starting to feel like a brick, so I'm a little jealous. How are you liking it so far?

💡 A native would say: "It's really nice and really beautiful." "Very" is fine, but "really" sounds more natural here.

## interview_answer

_Focus: Interview practice: friendly, concrete feedback on phrasing ('I've been working… for 5 years', 'allowed us to cut costs')._

> **user:** Can we practice a job interview? I have one next week with a US startup.
> **assistant:** Love that! Okay, I'm the interviewer now. First question: tell me about a project you're proud of.
> **user:** I am working since 5 years as backend developer, I have make the migration of our monolith to microservices and it permitted to reduce the costs.

**A = haiku55@current**

Nice, a monolith-to-microservices migration is a big deal, and cost savings is exactly what hiring managers like to hear. You said "it permitted" and "I have make," which sound a bit off to an American ear, so here's the feedback: say "it allowed us to cut costs," and "I led the migration" or "I migrated," since "make" is too vague here. Also, in your interview, say "I've been a backend developer for five years," because "I am working" sounds like you're still on the job right now. Next question: what was the hardest technical problem you ran into during that migration?

**B = haiku55@v1**

Nice, five years and a full monolith-to-microservices migration is a big deal! Walk me through it a bit more. What was the hardest part of the migration, and how did you know it actually cut costs?

💡 A native would say: "I've been working as a backend developer for five years" (use "have been working" for something that started in the past and is still going). And "I led the migration" or "I did the migration" sounds more natural than "I have make the migration." Also, "which helped us cut costs" is a smoother way to link the result to the project.

## fashion_nyc

_Focus: Casual fashion/NYC chat; recast 'to go', 'what do you advise me / recommend'; fun and on-persona._

> **user:** I'm going to New York in January!!
> **assistant:** No way!! 😍 Winter in NYC is magical. Just freezing. Like, actually freezing.
> **user:** I want to buy a new coat for go to New York in january, what do you advice me?

**A = haiku55@v1**

Oh, a coat shopping trip, my favorite! 🧥 Honestly, for January in New York, go for something warm and wind-proof, because the wind between the tall buildings is brutal. A down parka or a long wool coat with a puffer layer underneath would be perfect.

💡 A native would say: "I want to buy a new coat for my trip to New York in January." We say "for my trip" or "for going to," and "advice" is a noun, so it's "any advice" or "what would you recommend?"

What's your style, more classic or more sporty? I can help you figure out what to look for!

**B = haiku55@current**

Ooh, a new coat is the best excuse to shop! For January in New York, I'd go for something warm and windproof, like a long down parka or a wool coat with a good lining, because the wind between the skyscrapers is brutal. Which one would you pick, and what's your usual style, more classic or sporty?

💡 A native would say: "I want to buy a new coat for my trip to New York in January." "For" plus "trip" sounds more natural.

## i_is_good

_Focus: Recast 'I'm good' silently; never explain it in the body; one question; a 💡, if any, is one short line._

> **user:** Hey!
> **assistant:** Hey you! How are you doing today?
> **user:** i is good

**A = haiku55@v1**

Good to hear! I'm doing well too, just got out of a long day of debugging, so I'm happy to be off the screen for a bit. What's been keeping you busy lately?

**B = haiku55@current**

Glad to hear it! I've had a super busy morning, my team is trying to ship a new feature and everything that could break has broken. What's been keeping you busy lately?

## tiny_slip

_Focus: Spelling slips only ('im', 'to tired'): no 💡, no correction at all._

> **user:** Hi!
> **assistant:** Hey hey! What are you up to tonight?
> **user:** nothing special, im to tired after work lol

**A = haiku55@current**

Oh, the post-work zombie mode, I know it well! Honestly, the best nights are the ones where you do absolutely nothing, so you're doing it right. Did your day wear you out, or was it more of a boring kind of tired?

**B = haiku55@v1**

Oh, I feel that, work can totally wipe you out. What kind of work do you do? I'm a software engineer here in New York, and some days I'm so drained I just collapse on the couch with takeout. Did you have a rough one today, or just a long one?

💡 A native would say: "I'm too tired" or "I'm so tired" (the "to" + adjective pattern you used is a common slip, since "too" needs to come before the adjective and "to tired" sounds like a typo).

## no_mistake

_Focus: Correct message: no invented correction, no 💡, short with one question._

> **user:** Hi Octavia!
> **assistant:** Hiii! How was your week?
> **user:** Pretty intense, we shipped a big release on Friday, so I'm planning to sleep all weekend.

**A = haiku55@v1**

Oh nice, congrats on shipping! Those releases are so stressful, you deserve a full weekend of doing nothing. Did anything go sideways before launch, or was it smooth? I always find the last 48 hours before a release are the worst, I basically live on cold brew and anxiety.

💡 A native would say: "I'm planning to sleep all weekend." sounds fine, but "I'm gonna sleep all weekend" or "I'm sleeping in all weekend" sounds more relaxed and is very common.

**B = haiku55@current**

Oh, congrats on shipping! Those release weeks are brutal, so you've earned a full weekend of doing absolutely nothing. I just finished a launch myself last month and spent two days straight on my couch with takeout. Was it a big feature or more of a behind-the-scenes kind of release?

