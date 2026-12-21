#!/usr/bin/env node
// Pretends to be the game's TextToTalk plugin, so the app can be tried without
// Final Fantasy XIV running. Start the speech server and the app, then:
//
//   node scripts/fake-game.mjs                       a short scene with several characters
//   node scripts/fake-game.mjs "Well met, friend."   your own line(s)
//   node scripts/fake-game.mjs --speaker Alisaie --race Elezen --gender Female "Do keep up."
//   node scripts/fake-game.mjs --party --speaker "Mina Kupopo" --race Lalafell --gender Female "Pull in ten!"
//
// Options: --port 57575   --volume 0..1 (0 = the app plays the line silently)
//          --source AddonTalk|AddonBattleTalk|Chat   --body Adult|Child|Elderly
//          --party (the line is party chat: same as --source Chat with chat type 14)
//
// Close the game (or disable TextToTalk's websocket) first: both use the same port.
import { WebSocketServer } from "ws";

const args = process.argv.slice(2);
const opt = {
  port: 57575,
  volume: 1,
  speaker: "Guard",
  race: "Hyur",
  gender: "Male",
  source: "AddonTalk",
  body: "Adult",
};
const lines = [];
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === "--party") {
    opt.source = "Chat";
  } else if (a.startsWith("--")) {
    const key = a.slice(2);
    if (!(key in opt)) {
      console.error(`unknown option ${a}`);
      process.exit(2);
    }
    opt[key] = typeof opt[key] === "number" ? Number(args[++i]) : args[++i];
  } else {
    lines.push({
      speaker: opt.speaker,
      race: opt.race,
      gender: opt.gender,
      body: opt.body,
      text: a,
    });
  }
}

const SCENE = [
  {
    speaker: "Minfilia",
    race: "Hyur",
    gender: "Female",
    text: "Welcome back. I trust the road from Gridania treated you kindly?",
  },
  {
    speaker: "Thancred",
    race: "Hyur",
    gender: "Male",
    text: "Kindly enough, though I could have done without the rain.",
  },
  {
    speaker: "Papalymo",
    race: "Lalafell",
    gender: "Male",
    text: "Hmph. If you had left at dawn, as I suggested, you would have stayed dry.",
  },
  {
    speaker: "Y'shtola",
    race: "Miqo'te",
    gender: "Female",
    text: "Enough, the pair of you. We have more pressing matters to discuss.",
  },
  {
    speaker: "Storm Marauder",
    race: "Roegadyn",
    gender: "Male",
    text: "Aye! The Admiral awaits your report.",
  },
  {
    speaker: "Urianger",
    race: "Elezen",
    gender: "Male",
    text: "Pray attend, for the hour groweth late.",
  },
];
const script = lines.length ? lines : SCENE.map((l) => ({ body: "Adult", ...l }));

const say = (l) => ({
  Type: "Say",
  Speaker: l.speaker,
  NpcId: null,
  ModelCharaId: null,
  Race: l.race,
  Gender: l.gender,
  BodyType: l.body,
  Payload: l.text,
  RawPayload: l.text,
  PayloadTemplate: l.text,
  Voice: { Name: l.gender },
  StuttersRemoved: false,
  Source: opt.source,
  ChatType: opt.source === "Chat" ? 14 : null,
  Language: "English",
  Volume: opt.volume,
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const server = new WebSocketServer({ port: opt.port, path: "/Messages" });
server.on("error", (e) => {
  console.error(`cannot listen on port ${opt.port}: ${e.message}`);
  process.exit(1);
});
console.log(`pretending to be TextToTalk on ws://localhost:${opt.port}/Messages`);
console.log("waiting for the app to connect (it retries every 5 seconds)...");

let played = false;
server.on("connection", async (socket) => {
  if (played) return;
  played = true;
  console.log("the app connected");
  await sleep(500);
  for (const l of script) {
    console.log(`${l.speaker} (${l.race}, ${l.gender}): ${l.text}`);
    socket.send(JSON.stringify(say(l)));
    // roughly how long the line takes to speak, plus a breath
    await sleep(900 + l.text.length * 75);
  }
  await sleep(500);
  socket.close();
  server.close();
});
