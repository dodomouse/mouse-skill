"""Export a portable, offline shot list. No rendering, uploads or model calls."""
from html import escape
import json
from math import gcd
from pathlib import Path
import re
import tempfile

import canvas_renderer
import timeline


_DIRECTION = {
    "kinetic_hero": "由环境切入主体，停在轮廓清晰的定格画面。",
    "flow_diagram": "依次跟随各节点的动作，突出上下游的联系。",
    "concept_cards": "依次展示各个实例，保持相同取景尺度以便对比。",
    "code_terminal": "展示操作动作与设备反馈，屏幕内容留给后期合成。",
    "metric_chart": "用可比较的实物表现差异，数值留给后期标注。",
    "timeline_steps": "按步骤连续展示过程，在最后一步保持静止。",
    "product_showcase": "保持产品朝向，逐一展示参考图中的关键细节。",
    "acoustic_spec": "展示测量设备与声源的位置关系，避免虚构测量结果。",
    "external_clip": "沿用镜头说明中的动作，首尾留出剪辑余量。",
}


def _shot(scene, entities, ratio, items):
    visual = scene["visual"]
    kind = visual["kind"]
    cast = [entities[key] for key in scene.get("entity_ids", [])]
    names = [e.get("name", e["id"]) for e in cast]
    traits = [name + " · " + "、".join(e["immutable_traits"]) for name, e in zip(names, cast)]
    heading = visual.get("heading") or visual.get("headline") or scene["text"]
    detail = []
    for field in ("nodes", "cards", "steps", "metrics", "specs", "callouts"):
        detail.extend(item.get("label") or item.get("title") for item in visual.get(field, []))
    motion = visual.get("motion")
    prompt = dict(
        subject="、".join(names) or heading,
        scene=visual.get("prompt_notes") or heading,
        action=_DIRECTION[kind] + " → ".join(detail),
        camera="缓慢向主体推进，保持焦点稳定。" if motion == "push_in" else "保持稳定机位，完整保留主体轮廓。",
        lighting="柔光缓慢扫过表面，保留材质细节。" if motion == "light_sweep" else "柔和侧光，匹配相邻镜头的色温与阴影。",
        audio_direction="STRICTLY NO background music. No burned-in text or subtitles. "
                        "只保留环境声，配音、配乐和字幕由本地时间轴统一混音烧录。",
        continuity="\n".join(traits) or "保持相邻镜头的空间关系和运动方向。",
        constraints=f"{ratio} 画幅，底部预留字幕区域，勿添加水印或图文叠层。",
    )
    row = dict(scene_id=scene["id"], kind=kind, aspect_ratio=ratio,
               entity_ids=scene.get("entity_ids", []), narration=scene["text"],
               caption_text=scene.get("caption_text", scene["text"]), prompt=prompt)
    if "foley" in scene:
        cue = scene["foley"]
        sound = items.get(cue["asset_id"])
        if sound and (sound["kind"] != "audio" or not sound["path"].lower().endswith(".wav")):
            raise ValueError("Expected Foley WAV")
        row["foley"] = dict(cue, pending=sound is None)
    if direction := scene.get("direction"):
        row["direction"] = direction
        for field in ("camera", "action"):
            if field in direction:
                prompt[field] = direction[field]
    if kind == "external_clip":
        key = visual["asset_id"]
        if key in items and items[key]["kind"] != "video":
            raise ValueError(f"Expected a video for external clip: {key}")
        # Planning can precede acquisition. Rendering still requires a verified clip.
        row.update(asset_id=key, clip_in_us=visual.get("clip_in_us", 0), pending=key not in items)
    if "image_asset_id" in visual:
        row["image_asset_id"] = visual["image_asset_id"]
    return row


# Review hints only. Neither track is evidence of what the viewer actually hears.
_CUES = {
    "否定与限制": re.compile(r"不|没|无|未|禁止|仅限|除非|\b(?:not|no|never|without)\b|n['’]t\b", re.I),
    "数字与单位": re.compile(r"[+−-]?\d+(?:[.,]\d+)*[ \t]*(?:%|％|[A-Za-zμΩ℃]+|毫秒|秒|分钟|赫兹|分贝|倍|次|米|个)?"
                          r"|[零一二三四五六七八九十百千万两]{1,16}(?:毫秒|秒|分钟|赫兹|分贝|倍|次|米|个)"),
    "因果与条件": re.compile(r"因为|所以|导致|因此|只有|如果|才会|否则|\b(?:because|therefore|if|unless)\b", re.I),
}


def _review(shots, entities):
    trials = [s["scene_id"] for s in shots if s.get("direction", {}).get("motion_test")]
    ids = [s["scene_id"] for s in shots]
    focus = dict.fromkeys([ids[0], *(trials or [ids[len(ids)//2]]), ids[-1]])
    continuity = {key: [s["scene_id"] for s in shots if key in s["entity_ids"]] for key in entities}
    listen = {}
    for shot in shots:
        cues = {}
        for label, pattern in _CUES.items():
            terms = dict.fromkeys(m.group().strip() for text in (shot["narration"], shot["caption_text"])
                                  for m in pattern.finditer(text))
            if terms:
                cues[label] = list(terms)
        if cues:
            listen[shot["scene_id"]] = cues
    return dict(key_shots=list(focus), motion_tests=trials, continuity=continuity, listen_for=listen)


def _priorities(board):
    parts = ['<section><h2>优先看哪些镜头</h2><div class="cols">']
    for shot in board["shots"]:
        key = shot["scene_id"]
        if key not in board["review"]["key_shots"]:
            continue
        notes = shot.get("direction", {})
        roles = []
        if shot is board["shots"][0]:
            roles.append("开场")
        if "motion_test" in notes:
            roles.append("动作试拍")
        if shot is board["shots"][-1]:
            roles.append("收尾")
        parts.append(f'<div><small>{" / ".join(roles) or "中段候选"} · {escape(key)}</small>'
                     f'<p>{escape(notes.get("goal", shot["narration"]))}</p>')
        if "motion_test" in notes:
            parts.append(f'<p>试拍检查 · {escape(notes["motion_test"])}</p>')
        parts.append('</div>')
    parts.append('</div><p>以上为分镜预案。实拍或渲染后再核对画面与声音。</p></section>')
    return "".join(parts)


_HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>离线分镜工作台</title>
<style>
*{box-sizing:border-box}
body{margin:0 auto;padding:4vw;max-width:1200px;background:#10151d;color:#edf3f8;
font:16px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}
h1,h2,h3,p{margin:0 0 .75rem}h1{font-size:clamp(26px,5vw,48px)}
header{border-bottom:1px solid #394350;padding-bottom:1rem}
small,output{color:#68e7cc;font-weight:600;letter-spacing:.04em}
section,article{padding:1.4rem;margin:1.1rem 0;background:#1a222e;border-radius:14px}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,20rem),1fr));gap:1.5rem}
img{display:inline-block;width:min(100%,180px);height:132px;object-fit:contain;
border-radius:8px;margin:0 .5rem .5rem 0;background:#10151d}
p{white-space:pre-wrap}label{display:block;font-weight:600}
textarea{width:100%;height:16rem;padding:1rem;border:1px solid #3d4b5d;border-radius:8px;
resize:vertical;background:#10151d;color:#e0ebf6;font:14px/1.6 monospace}
button{padding:.6rem 1rem;border:0;border-radius:8px;background:#68e7cc;
color:#0b2123;font-weight:700;cursor:pointer;margin-right:1rem}
button:hover{background:#bcfff0}
</style></head><body>
"""


_END = """<script>
for(const image of document.querySelectorAll('img[data-ref]')){
  image.src=document.getElementById(image.dataset.ref).src;
}
for(const button of document.querySelectorAll('button')){
  button.addEventListener('click',async()=>{
    const field=button.parentElement.querySelector('textarea');
    const status=button.nextElementSibling;
    let copied=false;
    try{
      await navigator.clipboard.writeText(field.value);
      copied=true;
    }catch{
      field.focus();
      field.select();
      try{copied=document.execCommand('copy')}catch{}
    }
    status.textContent=copied?'已复制':'已选中，请按 Ctrl+C 或 ⌘C';
  });
}
</script></body></html>
"""


def _document(board, images):
    # Include each data URI only once, even if a photo recurs in all thirty shots.
    seen = set()

    def thumbnail(key):
        name = "photo-" + escape(key)
        if key in seen:
            return f'<img data-ref="{name}" alt="{escape(key)}">'
        seen.add(key)
        return f'<img id="{name}" src="{images[key]}" alt="{escape(key)}">'

    parts = [_HEAD, f'<header><small>离线分镜工作台 · {len(board["shots"])} 镜</small>',
             f'<h1>{escape(board["title"])}</h1><p>{escape(board["subtitle"])}</p></header>']
    parts.append(_priorities(board))
    if board["entity_bible"]:
        parts.append('<section><h2>跨镜头固定特征</h2><div class="cols">')
        for entity in board["entity_bible"]:
            parts.append(f'<div><h3>{escape(entity.get("name", entity["id"]))}</h3>')
            appearances = board["review"]["continuity"][entity["id"]]
            parts.append(f'<p>对照镜头 · {escape(" → ".join(appearances) or "未绑定")}</p>')
            parts.extend(thumbnail(key) for key in entity.get("reference_asset_ids", []))
            parts.append("<ul>")
            parts.extend(f"<li>{escape(trait)}</li>" for trait in entity["immutable_traits"])
            parts.append("</ul></div>")
        parts.append("</div></section>")
    for i, shot in enumerate(board["shots"], 1):
        label = "本地画布"
        if shot["kind"] == "external_clip":
            state = "待补片" if shot["pending"] else "已登记"
            label = f'外部视频 · {state} · {escape(shot["asset_id"])} · 入点 {shot["clip_in_us"]/1e6:g}s'
        prompt = escape(json.dumps(shot["prompt"], ensure_ascii=False, indent=2))
        parts.append(f'<article class="cols"><div><small>{i:02} · {shot["aspect_ratio"]} · {label}</small>'
                     f'<h2>{escape(shot["scene_id"])} · {escape(shot["kind"])}</h2>')
        notes = shot.get("direction", {})
        for field, label in (("goal", "镜头目的"), ("reference", "参考片观察")):
            if field in notes:
                parts.append(f'<small>{label}</small><p>{escape(notes[field])}</p>')
        if cue := shot.get("foley"):
            state = "待补" if cue["pending"] else "已登记"
            parts.append(f'<small>拟音 · {state}</small><p>{escape(cue["asset_id"])} · '
                         f'镜头开始后 {cue.get("offset_us", 0) / 1e6:g} 秒</p>')
        if "image_asset_id" in shot:
            parts.append(thumbnail(shot["image_asset_id"]))
        parts.append(f'<small>口播</small><p>{escape(shot["narration"])}</p>'
                     f'<small>字幕预览</small><p>{escape(shot["caption_text"])}</p>')
        cues = board["review"]["listen_for"].get(shot["scene_id"], {})
        reminder = "；".join(f"{name} · {'、'.join(terms)}" for name, terms in cues.items())
        parts.append(f'<p>复听提示 · {escape(reminder or "核对原意与断句")}</p>')
        parts.append('</div>'
                     f'<div><label>镜头提示单<textarea readonly spellcheck="false">{prompt}</textarea></label>'
                     '<button type="button">复制提示单</button><output aria-live="polite"></output></div></article>')
    return "".join(parts) + _END


def export_workbench(spec_path: Path | str, out_dir: Path | str, *,
                     base_assets: Path | str | None = None) -> dict:
    target = timeline.safe_path(out_dir)
    if target.exists():
        raise FileExistsError(target)
    spec, source = timeline._load(spec_path)
    canvas_renderer.validate_spec(spec)
    assets = canvas_renderer._base_ledger(base_assets)
    items = timeline._by_id(assets["items"])
    entities = timeline._by_id(spec.get("entity_bible", []))
    refs = [{"visual": {"image_asset_id": key}} for entity in entities.values()
            for key in entity.get("reference_asset_ids", [])]
    images = canvas_renderer._product_images(spec["scenes"] + refs, assets)
    canvas = spec.get("canvas", {"width": 1280, "height": 720})
    width, height = canvas["width"], canvas["height"]
    factor = gcd(width, height)
    ratio = f"{width//factor}:{height//factor}"
    shots = [_shot(scene, entities, ratio, items) for scene in spec["scenes"]]
    pending = list(dict.fromkeys(shot["asset_id"] for shot in shots if shot.get("pending")))
    board = dict(schema_version=1, title=spec["title"], subtitle=spec.get("subtitle", ""),
                 entity_bible=list(entities.values()), shots=shots, review=_review(shots, entities))
    target.parent.mkdir(parents=True, exist_ok=True)
    rel = target.relative_to(Path.cwd())
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".workbench-") as temp:
        stage = Path(temp) / "output"
        stage.mkdir()
        timeline._write(stage / "prompts.json", board)
        (stage / "storyboard.html").write_text(_document(board, images), encoding="utf-8")
        report = dict(schema_version=1, status="ok", spec_sha256=source["sha256"],
                      shot_count=len(shots), pending_clip_ids=pending,
                      html=(rel / "storyboard.html").as_posix(), prompts=(rel / "prompts.json").as_posix(),
                      receipt=(rel / "workbench_receipt.json").as_posix(),
                      html_sha256=timeline.sha256(stage / "storyboard.html"),
                      prompts_sha256=timeline.sha256(stage / "prompts.json"))
        timeline._write(stage / "workbench_receipt.json", report)
        if timeline.safe_path(target).exists():
            raise FileExistsError(target)
        stage.rename(target)
    return report
