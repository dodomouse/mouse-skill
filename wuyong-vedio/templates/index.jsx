import React from 'react';
import {AbsoluteFill, Composition, interpolate, registerRoot, useCurrentFrame} from 'remotion';

function Title() {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 24, 78, 89], [0, 1, 1, 0]);
  return <AbsoluteFill style={{background:'#102536',color:'white',alignItems:'center',justifyContent:'center'}}>
    <div style={{opacity,transform:'translateX('+(-80*(1-opacity))+'px)',font:'600 68px sans-serif',
      paddingLeft:40,borderLeft:'10px solid #42dcc2'}}>从想法到画面</div>
  </AbsoluteFill>;
}
registerRoot(() => <Composition id="Film" component={Title} durationInFrames={90} fps={30} width={1280} height={720}/>);
