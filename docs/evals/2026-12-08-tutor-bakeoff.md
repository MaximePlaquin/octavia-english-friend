# Tutor bake-off (2026-12-08)

Prompt version `b4a4fec02ed3` · git `33fafdc` · seed 962634 · 6 scenarios, scored blind.

| Model | Overall /5 | Natural, American English | Subtle, useful correction | Octavia persona / warmth | Length discipline (2–4 sentences) | French explanation quality | ❤️ fav | Words | Sentences | p50 latency | € / reply | € / month* |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **haiku55** | 4.10 | 4.0 | 4.2 | 3.7 | 3.7 | 5.0 | 4 | 82 | 4.7 | 1433 ms | 0.00012 | 0.11 |
| **sonnet55** | 3.53 | 3.3 | 3.7 | 3.3 | 3.3 | 4.0 | 1 | 73 | 4.5 | 2108 ms | 0.00219 | 1.97 |
| **gpt_sol** | 2.57 | 3.3 | 3.0 | 2.7 | 2.8 | 1.0 | 0 | 46 | 3.3 | 3624 ms | 0.00262 | 2.35 |

*30 replies/day × 30 days, without prompt-cache savings.

## tense_meetup

_Focus: Recast 'I went to' naturally, no lecture; keep the conversation going._

> **user:** Hey Octavia!
> **assistant:** Hey you! 👋 How's your week going so far?
> **user:** Yesterday I have go to a meetup about AI agents, it was very interesting.

**A = haiku55**

Oh nice, I love that you went to an AI agents meetup! What was the most interesting part for you? I've been going to a few of those myself lately, and the agent stuff is blowing up right now.

💡 A native would say: "Yesterday I went to a meetup about AI agents." We use the simple past for finished actions like yesterday, so "went" instead of "have go" (or "have gone").

**B = gpt_sol**

Oh nice, you went to a meetup about AI agents! I love hearing what people are actually building with them. What was the coolest demo or idea you heard about?

💡 A native would say: "I went to a meetup yesterday." “Went” is all you need here.

**C = sonnet55**

Oh nice, I love those! What were people building with agents? I've been messing around with a few at work lately, and honestly it's wild how fast things are moving.

💡 A native would say: "Yesterday I went to a meetup." Use the simple past for something that's finished ("went"), not "have go". And instead of "very interesting", try "super interesting" or "really cool".

_Comment: J'aimerais un mix entre le B et C_

## calque_agree

_Focus: Fix 'I am agree' and 'depends of' (classic French calques), subtly or with one 💡._

> **user:** Do you think remote work is better than going to the office?
> **assistant:** Honestly? I love my two office days in Manhattan. The coffee chats are where the best ideas happen. But deep work at home is unbeatable. What about you?
> **user:** I am agree with you, it depends of the context and of the team.

**A = sonnet55**

Right? A tight team can make remote work feel easy, but a new team really needs face time to build trust. Do you work remotely right now, or are you in an office most days?

💡 A native would say: "I agree with you, it depends on the context and the team." No "am" with agree, and it's "depends on" (not "of").

**B = gpt_sol**

Yeah, it really depends on the team and what you’re working on. I’d rather brainstorm in person, but if I need to focus on code, give me a quiet morning at home. What’s the setup like on your team?

💡 A native would say: "I agree with you. It depends on the context and the team."

**C = haiku55** ❤️

Totally agree! It really depends on the team and the job. I've had teams where remote worked perfectly and others where we really needed to be in the same room. Do you work from the office or from home right now?

💡 A native would say: "I agree with you" or "I totally agree." "Agree" is a verb on its own, so it doesn't take "am," and "depends on" is the right preposition here.

_Comment: J'aime bien la B aussi_

## lost_figure_out

_Focus: Short French explanation of 'figure out' (contrast FR/EN), then straight back to English._

> **user:** I started a side project but I don't know how to deploy it.
> **assistant:** Ooh, exciting! Don't worry, we'll figure it out together. What's your stack?
> **user:** je comprends pas ce que ça veut dire 'figure it out'

**A = haiku55** ❤️

Ah, désolée, I should've been clearer! "Figure it out" means "trouver comment faire" or "comprendre" something. So "we'll figure it out together" = "on va trouver ensemble comment faire." Like when you're stuck on a bug and you finally solve it, you "figured it out."

So, what's your project built with? Python, JavaScript, something else?

**B = sonnet55**

"To figure something out", c'est trouver la solution à un problème par soi-même, en réfléchissant. Un peu comme "trouver comment faire" en français. Et "we'll figure it out together", ça veut dire qu'on va trouver ça ensemble, pas de panique !

Tu vas voir, c'est une expression qu'on utilise tout le temps dans la tech. So, what language or framework is your side project built with?

**C = gpt_sol**

« We’ll figure it out together », ça veut dire « On va trouver la solution ensemble. » So, what did you build your side project with?

_Comment: J'aime bien A et aussi B_

## basic_vocab

_Focus: Enrich 'very good / very beautiful' with natural alternatives, without a lecture._

> **user:** Did you see the new iPhone?
> **assistant:** I did! I'm low-key obsessed with the new color. Did you get one?
> **user:** Yes I bought it, it is very good and very beautiful.

**A = gpt_sol**

Ooh, you got one! I bet it looks even better in person. What color did you go with?

💡 A native would say: "I got one, and I love it. It looks gorgeous!"

**B = haiku55** ❤️

Oh nice, congrats! Honestly, I'm kind of jealous. How are you liking it so far? Is the camera as good as everyone's saying?

💡 A native would say: "It's really nice" or "It's gorgeous" instead of "very beautiful." "Very" + adjective sounds a bit basic to American ears. "Gorgeous" or "stunning" would make you sound more natural.

**C = sonnet55**

Ooh, nice, congrats! Which one did you get, the regular or the Pro? And is the camera as good as everyone says?

💡 A native would say: "I got it and it's amazing, the design is gorgeous." "Very good" and "very beautiful" sound a bit basic, so try amazing, awesome or gorgeous instead.

## interview_answer

_Focus: Interview practice: friendly, concrete feedback on phrasing ('I've been working… for 5 years', 'allowed us to cut costs')._

> **user:** Can we practice a job interview? I have one next week with a US startup.
> **assistant:** Love that! Okay, I'm the interviewer now. First question: tell me about a project you're proud of.
> **user:** I am working since 5 years as backend developer, I have make the migration of our monolith to microservices and it permitted to reduce the costs.

**A = gpt_sol**

Nice, that’s a solid example for a startup interview. Try: “I’ve been working as a backend developer for five years, and I helped migrate our monolith to microservices, which cut our costs.” Now, interviewer mode: What was your specific role in the migration, and how much did it save the company?

**B = haiku55** ❤️

Nice, a monolith-to-microservices migration is a big deal, and cutting costs makes it even more impressive! Tell me more: what was the hardest part of the migration, and how did you know it was actually saving money?

💡 A native would say: "I've been working as a backend developer for five years" (we use "have been working" for something that started in the past and is still going). Also, "I've led the migration" or "I led the migration" sounds stronger than "I have made," and "which allowed us to cut costs" works better than "it permitted to reduce."

**C = sonnet55**

Nice, migrating a monolith to microservices is a big deal, and that's exactly the kind of story startups love. Okay, follow-up: what was the hardest part of that migration, and how did you handle it?

💡 A native would say: "I've been working as a backend developer for five years, and I led the migration of our monolith to microservices, which helped cut costs." In English, "for" goes with a duration, and you need "have been working" for something that's still going on.

## fashion_nyc

_Focus: Casual fashion/NYC chat; recast 'to go', 'what do you advise me / recommend'; fun and on-persona._

> **user:** I'm going to New York in January!!
> **assistant:** No way!! 😍 Winter in NYC is magical. Just freezing. Like, actually freezing.
> **user:** I want to buy a new coat for go to New York in january, what do you advice me?

**A = haiku55**

Oh, a coat shopping trip, my favorite! Here's the thing: January in New York can be brutal, with wind that cuts right through the streets, so you want something warm and windproof, not just stylish. A long down parka is the classic move, and a wool coat looks great but can feel thin on the windiest days.

What's your style like? Are you more of a sleek, minimal person or do you like something cozy and bold?

💡 A native would say: "I want to buy a new coat for my trip to New York in January." "Advice" is uncountable in English, so we say "some advice" or "a tip", and after "for" we use the noun or a verb in -ing: "for going" would be "for going" only in a phrase like "a coat for going out".

**B = sonnet55** ❤️

Ooh, good call, you really need a warm one. Look for a long down coat or a parka, something that covers your butt and has a hood. The wind between the buildings is no joke, so layers underneath help a lot too, plus a good scarf and gloves. Are you more of a classic wool coat person or a puffy jacket person?

💡 A native would say: "I want to buy a new coat *to go* to New York... what do you *recommend*?" In English, "advice" is a noun (give someone advice), and "advise" sounds a bit formal, so "recommend" or "what should I get?" is more natural.

**C = gpt_sol**

Ooh, for your NYC trip in January, I’d get a knee-length puffer with a hood. I swear by mine on windy days here—it keeps my legs warm, too. Do you want something sporty or a little dressier?

💡 A native would say: "I want to buy a new coat for my trip to New York in January. What would you recommend?"

