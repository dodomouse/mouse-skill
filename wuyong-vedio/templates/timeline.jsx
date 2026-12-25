import React from 'react';
import {AbsoluteFill, Audio, Composition, Img, OffthreadVideo, Sequence, registerRoot,
        staticFile, useCurrentFrame} from 'remotion';
import plan from './timeline.json';
import files from './files.json';

const fps = plan.fps.num / plan.fps.den;
const {width, height} = plan.canvas;
const cover = {width:'100%',height:'100%',objectFit:'contain'};
const preset = plan.motion_preset || 'editorial_clean';
const [paper, accent] = {
  editorial_clean:['#0b1b24','#58e4cb'], product_launch:['#0c1021','#97baff'],
  explainer_geometric:['#112f38','#ffd466'], kinetic_type:['#221220','#ff9369'],
}[preset];
const kinetic = preset === 'kinetic_type';
const ease = t => 1-Math.pow(1-Math.max(0,Math.min(1,t)), kinetic ? 6 : 4);
function Shot({scene, media}) {
  const frame = useCurrentFrame();
  const t = frame / Math.max(1,scene.end_frame - scene.start_frame - 1);
  if (scene.shot_type === 'stock_video')
    return <OffthreadVideo muted src={staticFile(media[0])} style={cover}
      trimBefore={Math.round((scene.clip_in_us || 0)*fps/1e6)}/>;
  if (scene.shot_type === 'data_card') {
    const time = frame / Math.min((scene.end_frame-scene.start_frame)*.8, fps*(kinetic ? .42 : .78));
    const enter = ease(time/.55);
    const geo = preset === 'explainer_geometric';
    const size = Math.min(width,height)*.46;
    return <AbsoluteFill>
      <div style={{position:'absolute',width:size,height:size,right:-size*.2,top:'8%',opacity:.34,
        border:'1px solid '+accent,borderRadius:geo?'16%':'50%',
        boxShadow:'0 0 0 '+size*.11+'px #ffffff07,0 0 0 '+size*.22+'px #ffffff04',
        background:preset==='product_launch'?'radial-gradient(circle at 32% 28%,'+accent+',transparent 70%)':'none',
        transform:'rotate('+(geo?32:0)+'deg) scale('+(.72+.28*ease(time))+')'}}/>
      <article style={{position:'relative',marginTop:height*.08,marginInline:'8%',paddingLeft:width*.03,
        borderLeft:width*.0055+'px solid '+accent,overflowWrap:'anywhere'}}>
        <h1 style={{fontSize:Math.min(width*.05,height*.07),margin:0,letterSpacing:'-.025em',
          fontWeight:kinetic?900:750,fontFamily:preset==='editorial_clean'?'"Songti SC",serif':'inherit',
          opacity:.35+.65*enter,transform:'translate('+(kinetic?-width*.12*(1-enter):0)+'px,'+
            (kinetic?0:height*.04*(1-enter))+'px)'}}>{scene.card.title}</h1>
        <ol style={{fontSize:Math.min(width*.032,height*.045),lineHeight:1.5,paddingLeft:'1.6em'}}>
          {scene.card.points.map((p,i)=>{
            const step = ease((time-.2)/.4-i/scene.card.points.length);
            return <li key={i} style={{opacity:step,transform:'translateX('+(-width*.025*(1-step))+'px)'}}>{p}</li>;
          })}
        </ol>
      </article>
    </AbsoluteFill>;
  }
  const zoom = scene.shot_type === 'ken_burns' ? 1 + ((scene.zoom ?? 1.12)-1)*(1-Math.cos(Math.PI*t))/2 : 1;
  return <AbsoluteFill style={{flexDirection:'row',overflow:'hidden'}}>
    {media.map((path,i) => <Img key={i} src={staticFile(path)}
      style={{...cover,width:scene.shot_type === 'split_screen'?'50%':'100%',transform:'scale('+zoom+')'}}/>)}
  </AbsoluteFill>;
}

function Film() {
  const frame = useCurrentFrame();
  const us = frame*1e6/fps;
  const cue = plan.cues.find(c => us>=c.start_us && us<c.end_us);
  return <AbsoluteFill style={{background:paper,color:'#faf8f1',fontFamily:'sans-serif'}}>
    <Audio src={staticFile('media/speech.wav')}/>
    {plan.scenes.map((s,i) => <Sequence key={s.id} from={s.start_frame} durationInFrames={s.end_frame-s.start_frame}>
      <Shot scene={s} media={files[i]}/>
    </Sequence>)}
    <div style={{position:'absolute',left:0,[preset==='editorial_clean'?'top':'bottom']:0,
      width:100*frame/Math.max(1,plan.total_frames-1)+'%',height:height*.0048,background:accent}}/>
    {cue && <aside style={{position:'absolute',bottom:'6%',left:'5%',width:'90%',textAlign:'center',
      overflowWrap:'anywhere',fontSize:Math.min(height*.048,width*.05),lineHeight:1.6,
      opacity:.5+.5*Math.min(1,(us-cue.start_us)/120000)}}>
      <strong style={{whiteSpace:'pre-wrap',background:'#071116df',padding:'.18em .52em',borderRadius:'.2em'}}>
        {cue.words?.length ? cue.words.map((w,i) => <span key={i}
          style={{color:us>=w.start_us && us<w.end_us?accent:'inherit'}}>{w.word}</span>) : cue.text}
      </strong>
    </aside>}
  </AbsoluteFill>;
}
registerRoot(() => <Composition id="Film" component={Film} durationInFrames={plan.total_frames}
  fps={fps} width={width} height={height}/>);
