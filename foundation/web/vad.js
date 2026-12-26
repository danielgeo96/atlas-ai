'use strict';
// Simple energy-based local turn detector. No audio leaves the browser until a turn finishes.
class TurnDetector {
  constructor({threshold=.025,startFrames=2,silenceMs=850,maxMs=20000,minMs=300}={}){
    this.threshold=threshold;this.startFrames=startFrames;this.silenceMs=silenceMs;this.maxMs=maxMs;this.minMs=minMs;this.reset();
  }
  reset(){this.frames=0;this.started=null;this.last=null;}
  sample(rms,time){
    if(!Number.isFinite(rms)||!Number.isFinite(time))return null;
    if(this.started===null){
      this.frames=rms>=this.threshold?this.frames+1:0;
      if(this.frames>=this.startFrames){this.started=time;this.last=time;return 'start';}
      return null;
    }
    if(rms>=this.threshold)this.last=time;
    if(time-this.started>=this.maxMs||time-this.last>=this.silenceMs){
      const valid=this.last-this.started>=this.minMs;
      this.reset();return valid?'end':'discard';
    }
    return null;
  }
}
if(typeof module!=='undefined')module.exports={TurnDetector};
