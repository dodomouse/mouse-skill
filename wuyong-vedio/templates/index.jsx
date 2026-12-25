import React from 'react';
import {AbsoluteFill, Composition, registerRoot, useCurrentFrame} from 'remotion';

function Title() {
  const frame = useCurrentFrame();
  const progress = frame/89;
  const orbit = 1-(1-progress)**3;
  const reveal = delay => {
    const enter = 1-(1-Math.min(1,Math.max(0,(frame-delay)/21)))**4;
    const exit = Math.max(0,(frame-78)/11);
    return {opacity:enter*(1-exit),transform:'translateY('+(40*(1-enter)-20*exit)+'px)'};
  };
  return <AbsoluteFill style={{background:'#102536',color:'#fffaf1',fontFamily:'sans-serif'}}>
    <div style={{position:'absolute',left:846,top:168,width:384,height:384,borderRadius:'50%',
      border:'2px solid #59e1ca',boxShadow:'0 0 0 56px #59e1ca10,0 0 0 112px #59e1ca08',
      transform:'rotate('+(-65+90*orbit)+'deg) scale('+(.7+.3*orbit)+')'}}>
      <div style={{position:'absolute',left:-13,top:179,width:26,height:26,background:'#59e1ca',borderRadius:'50%'}}/>
    </div>
    <div style={{position:'absolute',top:252,left:124}}>
      <header style={{...reveal(0),font:'600 23px monospace',letterSpacing:5,color:'#59e1ca'}}>01 / MOTION STUDY</header>
      <h1 style={{...reveal(4),margin:'30px 0 0',fontSize:96,letterSpacing:-2}}>从想法到画面</h1>
    </div>
    <div style={{position:'absolute',bottom:0,width:100*progress+'%',height:4,background:'#59e1ca'}}/>
  </AbsoluteFill>;
}
registerRoot(() => <Composition id="Film" component={Title} durationInFrames={90} fps={30} width={1280} height={720}/>);
