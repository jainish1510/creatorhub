"""Prompt library. Content types and assistant tasks are data, so adding one is a one-entry change."""
from __future__ import annotations

SYSTEM = ("You are a professional content writer and creative strategist for independent creators. "
          "Follow the brief exactly. Output only the requested content with no preamble, no explanations about what you did, and no markdown code fences. "
          "Never invent statistics, quotes or claims about real people. Do not promise views, virality or income.")

LENGTH_WORDS = {"short": 1, "medium": 2, "long": 4}

CONTENT_TYPES: list[dict] = [
    {"id": "youtube_ideas", "label": "YouTube video ideas", "platform": "YouTube", "group": "Ideas", "base_words": 220, "structure": "Give a numbered list of distinct video ideas. For each: a working title, a one-sentence angle, and why a viewer would click."},
    {"id": "youtube_script", "label": "YouTube script", "platform": "YouTube", "group": "Video scripts", "base_words": 450, "structure": "Write a spoken script with: HOOK (first 15 seconds), INTRO, numbered MAIN SECTIONS with spoken lines and [B-ROLL] cues, and a closing CTA. Mark section headings in caps."},
    {"id": "shorts_script", "label": "YouTube Shorts script", "platform": "YouTube Shorts", "group": "Video scripts", "base_words": 90, "structure": "Write a vertical-video script under 60 seconds: a 3-second HOOK line, fast beats of one idea each, an on-screen text suggestion per beat, and a loop-friendly ending."},
    {"id": "tiktok_script", "label": "TikTok script", "platform": "TikTok", "group": "Video scripts", "base_words": 90, "structure": "Write a TikTok script: HOOK line, 3–5 quick beats with on-screen text, and a closing line that invites comments."},
    {"id": "reel_script", "label": "Instagram Reel script", "platform": "Instagram", "group": "Video scripts", "base_words": 90, "structure": "Write an Instagram Reel script: HOOK, beats with on-screen text and shot suggestions, and a caption line at the end."},
    {"id": "x_post", "label": "X / Twitter post", "platform": "X", "group": "Social posts", "base_words": 40, "max_chars": 280, "structure": "Write a single post of at most 280 characters. If asked for a thread, number each post as 1/ 2/ and keep each under 280 characters."},
    {"id": "linkedin_post", "label": "LinkedIn post", "platform": "LinkedIn", "group": "Social posts", "base_words": 180, "max_chars": 3000, "structure": "Write a LinkedIn post: a strong first line, short paragraphs separated by blank lines, a concrete takeaway, and a closing question."},
    {"id": "instagram_caption", "label": "Instagram caption", "platform": "Instagram", "group": "Social posts", "base_words": 70, "max_chars": 2200, "structure": "Write an Instagram caption: attention-grabbing first line, short body, then the call to action."},
    {"id": "facebook_post", "label": "Facebook post", "platform": "Facebook", "group": "Social posts", "base_words": 90, "structure": "Write a friendly Facebook post that invites conversation."},
    {"id": "reddit_post", "label": "Reddit post", "platform": "Reddit", "group": "Social posts", "base_words": 220, "structure": "Write a Reddit post with a clear title line (prefixed 'Title:') and a genuine, non-promotional body that gives value first. Avoid marketing language."},
    {"id": "blog_article", "label": "Blog article", "platform": "Blog", "group": "Long-form", "base_words": 700, "structure": "Write an SEO-aware blog article with a title, an intro, H2 sections (use '## '), short paragraphs, and a conclusion."},
    {"id": "newsletter", "label": "Newsletter", "platform": "Email", "group": "Long-form", "base_words": 400, "structure": "Write an email newsletter: subject line, preview text, a warm opening, 2–3 valuable sections, and one clear call to action."},
    {"id": "educational", "label": "Educational content", "platform": "Any", "group": "Long-form", "base_words": 450, "structure": "Explain the topic clearly for learners: learning goals, simple explanation, an example, and a short recap quiz of 3 questions."},
    {"id": "gaming", "label": "Gaming content", "platform": "YouTube", "group": "Video scripts", "base_words": 380, "structure": "Write a gaming video script with a hook, context, gameplay commentary beats, and a closing call to action."},
    {"id": "product_review", "label": "Product review", "platform": "YouTube", "group": "Video scripts", "base_words": 450, "structure": "Write an honest review script: who it's for, what's good, what's not, price/value considerations, and a verdict. Do not invent specifications; use placeholders like [SPEC] where facts are needed."},
    {"id": "tutorial", "label": "Tutorial", "platform": "YouTube", "group": "Video scripts", "base_words": 450, "structure": "Write a step-by-step tutorial script: what the viewer will achieve, requirements, numbered steps, common mistakes, and a recap."},
    {"id": "storytelling", "label": "Storytelling video", "platform": "YouTube", "group": "Video scripts", "base_words": 500, "structure": "Write a narrated story with a hook, rising tension, a turning point, and a resolution. Include narration lines and visual cues."},
    {"id": "documentary", "label": "Documentary script", "platform": "YouTube", "group": "Video scripts", "base_words": 600, "structure": "Write a documentary-style narration in chapters with a cold open, chapter titles, narration, and suggested archival/B-roll visuals. Flag any claim that needs fact-checking with [VERIFY]."},
    {"id": "reaction_outline", "label": "Reaction video outline", "platform": "YouTube", "group": "Video scripts", "base_words": 250, "structure": "Write an outline for a reaction video: intro, pause-points with talking prompts, and a closing opinion. Remind the creator to follow fair-use and licensing rules for the reacted-to clip."},
    {"id": "faceless_concept", "label": "Faceless video concept", "platform": "YouTube", "group": "Ideas", "base_words": 300, "structure": "Describe a faceless video concept: title, narration outline, suggested visuals/stock/AI-image ideas per section, voiceover style, and music mood."},
]
CT = {c["id"]: c for c in CONTENT_TYPES}


def brand_block(brand: dict | None) -> str:
    if not brand:
        return ""
    parts = []
    if brand.get("channel_name"):
        parts.append(f"Channel: {brand['channel_name']}")
    if brand.get("description"):
        parts.append(f"About: {brand['description']}")
    if brand.get("tone"):
        parts.append(f"Writing tone: {brand['tone']}")
    if brand.get("audience"):
        parts.append(f"Audience: {brand['audience']}")
    if brand.get("hashtags"):
        parts.append("Preferred hashtags: " + " ".join(brand["hashtags"]))
    return "BRAND KIT\n" + "\n".join(parts) + "\n\n" if parts else ""


def build_generate(params: dict, brand: dict | None) -> list[dict]:
    ct = CT[params["type"]]
    words = int(ct["base_words"] * LENGTH_WORDS.get(params.get("length", "medium"), 2) / 2)
    if ct.get("max_chars"):
        words = min(words, ct["max_chars"] // 6)
    lines = [f"Create: {ct['label']} for {params.get('platform') or ct['platform']}.", f"Topic: {params['topic']}"]
    for k, lab in (("audience", "Target audience"), ("tone", "Tone"), ("style", "Content style"), ("language", "Language"), ("cta", "Call to action to include")):
        if params.get(k):
            lines.append(f"{lab}: {params[k]}")
    lines.append(f"Approximate length: {words} words ({params.get('length', 'medium')}).")
    hp = params.get("hashtags", "none")
    lines.append({"none": "Do not include hashtags.", "few": "End with 3–5 relevant hashtags.", "many": "End with 8–12 relevant hashtags."}.get(hp, "Do not include hashtags."))
    if params.get("source_text"):
        lines.append("Base it on this source material:\n" + params["source_text"][:6000])
    lines.append("\nStructure: " + ct["structure"])
    if params.get("variation_hint"):
        lines.append(params["variation_hint"])
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": brand_block(brand) + "\n".join(lines)}]


VARIATION_HINTS = ["Take a straightforward, clear approach.", "Take a more surprising, curiosity-driven approach.", "Take a warm, personal, story-led approach.",
                   "Take a punchy, high-energy approach.", "Take a calm, expert, authoritative approach."]

LIST_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}}}, "required": ["items"]}

# list=True: the model returns {"items":[...]} using constrained decoding; each item becomes one variant.
ASSIST_TASKS: dict[str, dict] = {
    "script": {"label": "Script writer", "input": "Topic or notes", "prompt": "Write a spoken video script from these notes. Include a hook, body and call to action.\n\nNOTES:\n{input}"},
    "hook": {"label": "Hook generator", "input": "Topic or draft", "list": True, "n": 8, "prompt": "Write {n} different opening hooks (first line of a video or post) for this. Each under 20 words, each using a different technique (question, bold claim, story, number, contrast, etc).\n\nTOPIC:\n{input}"},
    "title": {"label": "Title generator", "input": "Topic or script", "list": True, "n": 10, "prompt": "Write {n} video title options for this. Keep each under 70 characters, honest (no false promises), and varied in style.\n\nCONTENT:\n{input}"},
    "description": {"label": "Description generator", "input": "Video summary or script", "prompt": "Write a YouTube description: a 2-sentence summary with the main keyword early, a short bullet list of what viewers will learn, a placeholder line for timestamps ([00:00] Intro), and a call to action.\n\nCONTENT:\n{input}"},
    "caption": {"label": "Caption generator", "input": "What the post is about", "list": True, "n": 5, "prompt": "Write {n} social media caption options for this post, each with a hook line and call to action.\n\nPOST:\n{input}"},
    "hashtag": {"label": "Hashtag generator", "input": "Topic or caption", "list": True, "n": 15, "prompt": "Suggest {n} relevant hashtags (each starting with #) mixing broad, niche and specific tags. No banned or misleading tags.\n\nTOPIC:\n{input}"},
    "seo": {"label": "SEO optimizer", "input": "Title, description or article", "prompt": "Review this content for search/discovery optimisation. Output: 1) primary and secondary keyword suggestions, 2) an improved title, 3) an improved first paragraph/description, 4) 5 specific improvements. Be honest that these are suggestions, not guaranteed rankings.\n\nCONTENT:\n{input}"},
    "rewrite": {"label": "Content rewriter", "input": "Text to rewrite", "options": ["tone"], "prompt": "Rewrite the following text{tone_clause}. Keep the meaning and facts unchanged.\n\nTEXT:\n{input}"},
    "grammar": {"label": "Grammar correction", "input": "Text to correct", "prompt": "Correct grammar, spelling and punctuation in the text below. Keep the author's voice and meaning. Output only the corrected text.\n\nTEXT:\n{input}"},
    "summarize": {"label": "Summarizer", "input": "Text to summarise", "prompt": "Summarise the following in 5 concise bullet points, then give a one-sentence takeaway.\n\nTEXT:\n{input}"},
    "outline": {"label": "Outline generator", "input": "Topic", "prompt": "Create a structured outline (sections with 2–4 sub-points each) for a piece of content on this topic.\n\nTOPIC:\n{input}"},
    "image_prompt": {"label": "Image prompt enhancer", "input": "Short image idea", "prompt": "Rewrite this short idea as one detailed image-generation prompt (subject, setting, lighting, lens/style, mood), under 70 words, comma-separated phrases. Output only the prompt.\n\nIDEA:\n{input}"},
    "story": {"label": "Story generator", "input": "Premise", "prompt": "Write a short, engaging story from this premise, with a clear beginning, middle and end.\n\nPREMISE:\n{input}"},
    "cta": {"label": "CTA generator", "input": "Goal and context", "list": True, "n": 8, "prompt": "Write {n} call-to-action lines for this goal. Each should be specific, natural and non-pushy.\n\nGOAL:\n{input}"},
    "video_to_post": {"label": "Video-to-post repurposing", "input": "Video transcript or script", "options": ["platform"], "prompt": "Turn this video transcript into a {platform} post that stands on its own. Keep the key insight and voice.\n\nTRANSCRIPT:\n{input}"},
    "long_to_short": {"label": "Long-form to short-form", "input": "Long text or transcript", "prompt": "Convert this long-form content into a ~45-second short-form video script: a hook, 3 fast beats, and a closing line. Keep only the strongest idea.\n\nCONTENT:\n{input}"},
}

# Directory tools that need an LLM
LLM_TOOLS: dict[str, dict] = {
    "username": {"label": "Username generator", "cat": "Names & identity", "fields": ["Interests or niche"], "list": True, "n": 15, "prompt": "Generate {n} unique, memorable, easy-to-spell usernames for a creator in this niche. No real brand names.\n\nNICHE:\n{input}"},
    "channel_name": {"label": "Channel name generator", "cat": "Names & identity", "fields": ["Channel topic"], "list": True, "n": 12, "prompt": "Generate {n} channel name ideas for this topic: short, brandable, no trademarks.\n\nTOPIC:\n{input}"},
    "bio": {"label": "Bio generator", "cat": "Names & identity", "fields": ["About you and your content"], "list": True, "n": 5, "prompt": "Write {n} short social-media bios (under 150 characters each) for this creator.\n\nABOUT:\n{input}"},
    "ideas": {"label": "Content idea generator", "cat": "Ideas", "fields": ["Niche or theme"], "list": True, "n": 12, "prompt": "Give {n} specific content ideas (each one line, with the angle) for this niche.\n\nNICHE:\n{input}"},
    "viral_formats": {"label": "Format brainstorming assistant", "cat": "Ideas", "fields": ["Topic"], "list": True, "n": 8, "prompt": "Brainstorm {n} proven content formats (e.g. listicle, myth-busting, before/after, day-in-the-life, challenge) applied to this topic. For each give the format name and a concrete example. These are brainstorming prompts, not predictions of performance.\n\nTOPIC:\n{input}"},
    "quotes": {"label": "Quote generator", "cat": "Ideas", "fields": ["Theme"], "list": True, "n": 10, "prompt": "Write {n} short original quotes (under 140 characters) on this theme, suitable for graphics. Do not attribute them to real people.\n\nTHEME:\n{input}"},
    "community_post": {"label": "Community post generator", "cat": "Posts", "fields": ["Topic"], "list": True, "n": 5, "prompt": "Write {n} YouTube community-tab posts that spark engagement on this topic.\n\nTOPIC:\n{input}"},
    "poll": {"label": "Poll generator", "cat": "Posts", "fields": ["Topic"], "list": True, "n": 5, "prompt": "Write {n} audience polls on this topic. Each item: the question followed by 2–4 answer options in the same string, separated by ' | '.\n\nTOPIC:\n{input}"},
    "thumbnail_text": {"label": "Thumbnail text generator", "cat": "Posts", "fields": ["Video topic"], "list": True, "n": 12, "prompt": "Write {n} thumbnail text options of 1–4 words each (punchy, readable, honest).\n\nVIDEO:\n{input}"},
    "storyboard": {"label": "Script-to-storyboard converter", "cat": "Video", "fields": ["Script"], "prompt": "Convert this script into a shot-by-shot storyboard. For each shot give: Shot number, Visual description, Camera/framing, On-screen text, Voiceover line. Use a numbered list.\n\nSCRIPT:\n{input}"},
    "brand_voice": {"label": "Brand voice analyzer", "cat": "Analysis", "fields": ["Sample of your writing"], "prompt": "Analyse the writing sample's brand voice. Output: tone descriptors, sentence-length habits, vocabulary level, typical phrases, and a 3-sentence 'voice guide' another writer could follow.\n\nSAMPLE:\n{input}"},
}


def build_assist(task_id: str, text: str, brand: dict | None, **opts) -> tuple[list[dict], dict | None]:
    t = ASSIST_TASKS.get(task_id) or LLM_TOOLS.get(task_id)
    n = int(opts.get("n") or t.get("n") or 8)
    tone = opts.get("tone")
    prompt = t["prompt"].format(input=text, n=n, tone_clause=f" in a {tone} tone" if tone else "", platform=opts.get("platform") or "social media")
    if t.get("list"):
        prompt += '\n\nReturn JSON: {"items": ["...", "..."]} with exactly one string per option.'
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": brand_block(brand) + prompt}], (LIST_SCHEMA if t.get("list") else None)


REPURPOSE_OUTPUTS: dict[str, dict] = {
    "shorts_concepts": {"label": "Shorts concepts", "default": 5, "type": "shorts_script", "each": True},
    "tiktok_scripts": {"label": "TikTok scripts", "default": 5, "type": "tiktok_script", "each": True},
    "reel_concepts": {"label": "Instagram Reel concepts", "default": 5, "type": "reel_script", "each": True},
    "x_posts": {"label": "X posts", "default": 3, "type": "x_post", "each": True},
    "linkedin_posts": {"label": "LinkedIn posts", "default": 2, "type": "linkedin_post", "each": True},
    "blog": {"label": "Blog article", "default": 1, "type": "blog_article", "each": True},
    "newsletter": {"label": "Newsletter", "default": 1, "type": "newsletter", "each": True},
    "quotes": {"label": "Quote ideas", "default": 10, "assist": "quotes"},
    "thumbnail_concepts": {"label": "Thumbnail concepts", "default": 5, "assist": "thumbnail_text"},
    "titles": {"label": "Titles", "default": 10, "assist": "title"},
    "descriptions": {"label": "Description", "default": 1, "assist": "description"},
}

BRIEF_SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}, "key_points": {"type": "array", "items": {"type": "string"}}, "notable_quotes": {"type": "array", "items": {"type": "string"}}, "tone": {"type": "string"}}, "required": ["summary", "key_points"]}


def build_brief(chunk: str, prior: str = "") -> list[dict]:
    p = ("Extract a source brief from this transcript section" + (" and merge it with the brief so far" if prior else "") +
         ". Return JSON with: summary (3-5 sentences), key_points (up to 10 short strings), notable_quotes (up to 5 exact short quotes from the text), tone (a few words)."
         + (f"\n\nBRIEF SO FAR:\n{prior}" if prior else "") + f"\n\nTRANSCRIPT SECTION:\n{chunk}")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": p}]


CLIP_SCHEMA = {"type": "object", "properties": {"ratings": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "integer"}, "score": {"type": "number"}, "title": {"type": "string"}, "reason": {"type": "string"}}, "required": ["id", "score"]}}}, "required": ["ratings"]}


def build_clip_rating(cands: list[dict]) -> list[dict]:
    body = "\n\n".join(f"[{i}] ({c['end'] - c['start']:.0f}s) {c['text'][:700]}" for i, c in enumerate(cands))
    p = ("Rate each transcript excerpt as a standalone short video clip from 0 to 10. Reward: a strong opening line, one clear idea, a payoff, and no need for outside context. "
         'Penalise rambling, missing context, or cut-off sentences. Return JSON {"ratings":[{"id":0,"score":7,"title":"short title","reason":"one sentence"}]}.\n\n' + body)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": p}]
