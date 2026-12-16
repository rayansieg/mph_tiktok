const API = require('node-haxball')();
const fs = require('fs');
const [,, input, output] = process.argv;
const raw = new Uint8Array(fs.readFileSync(input));
const data = API.Replay.readAll(raw);
const ticks = [], kicks = [], goals = [], chats = [], joins = [];
let reader;
const r6 = (v) => Math.round(v * 100) / 100;
const cb = {
  onGameTick() {
    if (ticks.length && ticks[ticks.length-1][0]===reader.getCurrentFrameNo()) return;
    const gs = reader.gameState; if (!gs) return;
    const discs = gs.physicsState.discs;
    const ball = discs[0];
    const pl = [];
    for (const p of reader.state.players) {
      if (!p.disc || p.team.id === 0) continue;
      pl.push([p.id, p.team.id, r6(p.disc.pos.x), r6(p.disc.pos.y), r6(p.disc.speed.x), r6(p.disc.speed.y), p.input]);
    }
    ticks.push([reader.getCurrentFrameNo(), gs.redScore, gs.blueScore, r6(gs.timeElapsed), gs.state, r6(ball.pos.x), r6(ball.pos.y), r6(ball.speed.x), r6(ball.speed.y), pl]);
  },
  onPlayerBallKick(id) { kicks.push([reader.getCurrentFrameNo(), id]); },
  onTeamGoal(teamId) { goals.push([reader.getCurrentFrameNo(), teamId]); },
  onPlayerChat(id, msg) { chats.push([reader.getCurrentFrameNo(), id, msg]); },
  onPlayerTeamChange(id, teamId) { joins.push([reader.getCurrentFrameNo(), id, teamId]); },
  onEnd() { done(); },
  onDestinationTimeReached() { done(); },
};
let finished = false;
function done() {
  if (finished) return; finished = true;
  const gs0 = data.roomData;
  const st = reader.state;
  const players = {}; for (const p of data.roomData.players) players[p.id] = { name: p.name.trim(), team: p.team.id };
  for (const p of st.players) players[p.id] = { name: p.name.trim(), team: p.team.id };
  const stadium = data.roomData.stadium;
  const out = { totalFrames: data.totalFrames, goalMarkers: data.goalMarkers, players, stadium: { name: stadium.name, width: stadium.width, height: stadium.height }, ticks, kicks, goals, chats, joins };
  fs.writeFileSync(output, JSON.stringify(out));
  console.log('ticks', ticks.length, 'kicks', kicks.length, 'goals', goals.length, 'chats', chats.length);
  process.exit(0);
}
let rafId=0; reader = API.Replay.read(raw, cb, { requestAnimationFrame: (f)=>{ const id=++rafId; setImmediate(()=>f(performance.now())); return id; }, cancelAnimationFrame: ()=>{} });
reader.setSpeed(0);
(async()=>{
  const tick = () => new Promise(r=>setImmediate(r));
  for (let f=1; f<=reader.maxFrameNo; f++) {
    reader.setCurrentFrameNo(f);
    let n=0; while (reader.getCurrentFrameNo() < f && n++ < 50) await tick();
    cb.onGameTick();
  }
  done();
})();
setInterval(()=>console.error('frame', reader.getCurrentFrameNo(), 'ticks', ticks.length, 'speed', reader.getSpeed(), 'time', reader.getTime()), 3000);
