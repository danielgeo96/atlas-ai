'use strict';
// Schedule raw signed little-endian PCM without waiting for the full WAV.
class PCMPlayer {
  constructor(ctx){this.ctx=ctx;this.nodes=new Set();this.next=0;}
  get playing(){return this.nodes.size>0;}
  push(bytes){
    if(!bytes.length||bytes.length%2||bytes.length>1048576)throw new Error('Invalid audio chunk');
    const samples=bytes.length/2,buffer=this.ctx.createBuffer(1,samples,24000);
    const channel=buffer.getChannelData(0),view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    for(let i=0;i<samples;i++)channel[i]=view.getInt16(i*2,true)/32768;
    const now=this.ctx.currentTime;
    if(this.next-now>45)throw new Error('Audio queue limit');
    const node=this.ctx.createBufferSource();node.buffer=buffer;node.connect(this.ctx.destination);
    const start=Math.max(now+.025,this.next);
    this.next=start+samples/24000;
    this.nodes.add(node);node.onended=()=>{this.nodes.delete(node);node.disconnect();};
    node.start(start);
  }
  stop(){for(const n of this.nodes){n.onended=null;try{n.stop();}catch(_){}n.disconnect();}this.nodes.clear();this.next=0;}
}
function pcmWav(parts,rate=24000){
 const size=parts.reduce((n,p)=>n+p.length,0);
 if(size<2||size%2||size>1950000)throw new Error('Invalid WAV');
 const out=new Uint8Array(44+size),v=new DataView(out.buffer);
 const str=(offset,s)=>{for(let i=0;i<s.length;i++)out[offset+i]=s.charCodeAt(i);};
 str(0,'RIFF');v.setUint32(4,36+size,true);str(8,'WAVE');str(12,'fmt ');v.setUint32(16,16,true);
 v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);
 v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,'data');v.setUint32(40,size,true);
 let pos=44;for(const part of parts){out.set(part,pos);pos+=part.length;}return out;
}
if(typeof module!=='undefined')module.exports={PCMPlayer,pcmWav};
