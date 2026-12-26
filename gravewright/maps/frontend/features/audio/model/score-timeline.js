// The server projects the tracks that start within the next five seconds (soundtrack.py).
// Read a little inside that window, so the following track is already in the answer.
const LEAD=4.5;

/**
 * Server time at which a playlist has a further track to announce, or null.
 *
 * Track changes follow the clock, so no commit notifies them. The next track starts when
 * the latest announced one begins to fade out. A time this state already covers is not
 * repeated: that answer had nothing after its last track.
 */
export function nextScoreRead(score){
 if(score?.state!=='playing')return null;
 const tracks=(score.playbacks||[]).filter(row=>row.state==='playing'&&!row.loop&&!row.fade);
 if(!tracks.length)return null;
 const last=tracks.reduce((a,b)=>b.startedAt>a.startedAt?b:a);
 const at=last.startedAt+last.duration-(last.fadeOut||0)-LEAD;
 return at>score.serverTime?at:null;
}
