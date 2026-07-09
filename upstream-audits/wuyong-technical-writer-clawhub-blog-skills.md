# wuyong-technical-writer ClawHub Blog Skills No-Vendor Audit

## No-Vendor Statement

This audit is a source registry and adoption note only. It does not copy third-party `SKILL.md`, scripts, templates, installers, package metadata, prompt packs, examples, images, or long passages. External links are used only to record source cards, generic claim mapping, adoption decisions, risks, and local original design implications for `wuyong-technical-writer`.

`wuyong-technical-writer` remains a repo-managed `wuyong-*` skill and does not vendor third-party sources. Image generation is host-tool-mediated; if no host image tool is available, output `image_status=prompt_only`. Generated images must be labeled as generated schematics and must not impersonate screenshots, real products, customer sites, or real experiment photos. SEO metadata must not override evidence, source boundaries, technical accuracy, or unsupported claim gates. The audit was written before the fiction-writing split; current fiction and novel writing belongs to `wuyong-novel-writer`.

## Source Cards

| source_id | URL | access_status | summary | risk |
| --- | --- | --- | --- | --- |
| clawhub-xavier-blog-writer-zh | https://clawhub.ai/xavier-ljf/skills/blog-writer-zh | inaccessible/manual_paste_required | User-provided reference for Chinese long-form blog writing. Not adopted directly and no content is copied. | Treat as unverified until manually pasted or independently re-reviewed; do not infer workflow details. |
| clawhub-liusaikang-blog-generation | https://clawhub.ai/liusaikang/skills/blog-generation | accessible/no-vendor-summary-only | Chinese technical blog writing reference emphasizing natural tone, short paragraphs, concrete angle collection, draft-feedback-iteration workflow, and avoiding obvious AI style. | Some examples are personal/opinion oriented; adapt only generic workflow ideas and avoid copying language or examples. |
| clawhub-huajianjiu-blog-seo-writer | https://clawhub.ai/huajianjiu000/blog-seo-writer | accessible/no-vendor-summary-only | SEO blog reference emphasizing keyword input, H2/H3 structure, meta description, internal/external link suggestions, related questions, FAQ, and image alt text. | SEO guidance can over-optimize or weaken technical accuracy; adopt only as metadata checks, not as ranking guarantees. |
| clawhub-mtsatryan-ah-blog-writer | https://clawhub.ai/mtsatryan/skills/ah-blog-writer | inaccessible/manual_paste_required | User-provided reference for SEO and blog strategy. Not adopted directly and no content is copied. | Treat as unverified until manually pasted or independently re-reviewed; do not infer implementation or templates. |
| clawhub-tomstools-blog-writer | https://clawhub.ai/tomstools11/skills/blog-writer | accessible/no-vendor-summary-only | Blog workflow reference emphasizing distinctive voice, research review, practical perspective, complete draft workflow, and publication-oriented process. | Voice matching and publication integrations are user-specific; reject productized platform assumptions and any external app coupling. |
| clawhub-blog-image-claw-skill | https://clawhub.ai/barbaraledbettergq/skills/blog-image-claw-skill | accessible/no-vendor-summary-only | Blog image generation reference involving image prompts/API use, style/size options, token requirement, and direct generated image output. | Requires third-party API/token and external image service; reject vendored API script and adopt only prompt-pack / image manifest safety ideas. |

## Claim Map

| claim_id | generic idea | local adoption implication | status |
| --- | --- | --- | --- |
| natural-technical-zh | Chinese technical blogs should sound natural, short, concrete, and engineer-like rather than generic AI prose. | Add `technical-natural-zh` style with AI-fluff, hard-sell, internal-source-language, and parameter-dump checks. | adopt |
| brief-first-workflow | Writing should start by collecting topic, audience, angle, evidence, and constraints before drafting. | Add article brief template and require brief before outline/draft. | adopt |
| content-type-routing | Technical articles need different structures for tutorial/blog, diagnosis, solution, application note, knowledge-base, and buyer decision content. | Add `content_type` index and per-content-type references. | adopt |
| seo-metadata-pack | SEO output should include title, meta description, slug, tags, H2/H3 structure, related questions, FAQ, link suggestions, and alt text. | Add `seo-and-metadata.md` and SEO checks while preserving accuracy over keyword density. | adapt |
| iteration-and-review | Drafts should be reviewed and revised before publish-ready output. | Add editorial gates and publish package checklist; no external publication automation. | adapt |
| image-prompt-pack | Blog image generation benefits from prompt schema, style/aspect ratio, alt text, caption, and manifest. | Add image brief template, prompt pack, image manifest, and `image_status=prompt_only` fallback. | adopt |
| external-image-api | Blog image skill may call third-party API/token scripts. | Reject for this skill; image generation depends on host tool only or prompt pack output. | reject |
| platform-publication | Some blog skills integrate with Notion or platform-specific export. | Reject as default; `wuyong-technical-writer` should output portable publish package only. | reject |
| inaccessible-source-inference | Inaccessible references should not be summarized from memory or assumptions. | Mark as `inaccessible/manual_paste_required`; do not use unobserved details. | adopt |

## Adoption Matrix

| source_id | adopt | adapt | reject | inaccessible | manual_paste_required | decision |
| --- | --- | --- | --- | --- | --- | --- |
| clawhub-xavier-blog-writer-zh |  |  |  | yes | yes | Do not use content; keep source card only. |
| clawhub-liusaikang-blog-generation | natural tone, short paragraphs, concrete writing flow | content types and iteration workflow | personal anecdotes as required style |  |  | Adopt generic Chinese technical-blog writing principles only. |
| clawhub-huajianjiu-blog-seo-writer | SEO metadata fields | keyword guidance as accuracy-preserving metadata | ranking guarantees and generic marketing conversion claims |  |  | Adapt SEO support into technical article output contract. |
| clawhub-mtsatryan-ah-blog-writer |  |  |  | yes | yes | Do not use content; keep source card only. |
| clawhub-tomstools-blog-writer | brief/research/review workflow idea | publish package concept | Notion or personal voice library coupling |  |  | Adapt workflow discipline without copying platform integration. |
| clawhub-blog-image-claw-skill | image prompt schema concept | style/size/options become host-tool-neutral image brief | third-party API script, token handling, external image URL claims |  |  | Adopt prompt-pack and manifest pattern, reject external API dependency. |
