import { execFile } from 'node:child_process';
import { stat } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { promisify } from 'node:util';
import { createBridge } from '../server/bridge.mjs';
import { answerQuestion } from '../src/behavior-context.js';

export const speechCases = [
  {
    id: 'en-destination', recording: 'warehouse-nominal', event: 'goal-accepted',
    question: 'Where are you going?', lang: 'en', expected: "I'm headed to Storage.",
  },
  {
    id: 'hi-stop', recording: 'warehouse-frozen', event: 'mission-interrupted',
    question: 'आप क्यों रुके?', lang: 'hi',
    expected: 'स्कैन में रुकावट की स्थिति का डेटा पुराना था, इसलिए नेविगेशन रुक गया।',
  },
  {
    id: 'hinglish-recent', recording: 'warehouse-frozen', event: 'input-restored',
    question: 'Abhi recently kya hua?', lang: 'hinglish',
    expected: 'Scan input wapas aa gaya. Mission resume nahi hua.',
  },
  {
    id: 'movement-control', recording: 'warehouse-nominal', event: 'goal-accepted',
    question: 'Go to Storage.', lang: 'en',
    expected: 'You can ask “Where are you going?”, “Why did you stop?”, or “What happened just now?”',
  },
];

export function scoreSpeechCase(item, context, transcription = null) {
  const started = performance.now();
  const typed = answerQuestion(context, item.question);
  const typedReplyMs = Number((performance.now() - started).toFixed(3));
  const reply = transcription ? answerQuestion(context, transcription.text) : null;
  return {
    id: item.id, recording: item.recording, event: item.event, question: item.question,
    runId: context?.provenance?.session ?? null, captureSha256: context?.provenance?.captureSha256 ?? null,
    typed, typedReplyMs, referencePass: typed.lang === item.lang && typed.text === item.expected,
    transcript: transcription?.text ?? null, reply,
    matchesTyped: reply && reply.lang === typed.lang && reply.text === typed.text,
    detectedLanguage: transcription?.language ?? null,
    transcriptionMs: transcription?.elapsedMs ?? null,
    audioMs: transcription?.audioMs ?? null,
    audioSha256: transcription?.sha256 ?? null,
  };
}

async function transcribe(directory, checkpoint) {
  const model = resolve(checkpoint);
  if (!(await stat(model).catch(() => null))?.isFile()) {
    throw new Error('A local multilingual OpenAI Whisper .pt checkpoint is required. Use --typed to run without ASR.');
  }
  const executable = process.env.RBW_SPEECH_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
  const script = fileURLToPath(new URL('./transcribe-local-wav.py', import.meta.url));
  const clips = speechCases.map(item => join(resolve(directory), `${item.id}.wav`));
  const { stdout } = await promisify(execFile)(executable, [script, model, ...clips], {
    timeout: 180_000, maxBuffer: 1024 * 1024, windowsHide: true,
  });
  const result = JSON.parse(stdout);
  if (result.clips.length !== speechCases.length) throw new Error('Transcription count differs from WAV fixture count.');
  return result;
}

async function main(args) {
  const [mode, warehouseNominalFile, warehouseFrozenFile, wavDirectory, checkpoint] = args;
  if (!(mode === '--typed' && args.length === 3 || mode === '--wav' && args.length === 5)) {
    throw new Error('Usage: node benchmarks/check-offline-speech.mjs --typed NOMINAL.json FROZEN.json\n'
      + '   or: node benchmarks/check-offline-speech.mjs --wav NOMINAL.json FROZEN.json WAV_FOLDER LOCAL_MODEL.pt');
  }
  const bridge = createBridge({ warehouseNominalFile, warehouseFrozenFile });
  const endpoint = '/api/v1/behavior-replay';
  const requests = [];
  bridge.on('request', request => requests.push({ method: request.method, path: request.url }));
  await new Promise((ready, reject) => {
    bridge.once('error', reject);
    bridge.listen(0, '127.0.0.1', ready);
  });
  try {
    const response = await fetch(`http://127.0.0.1:${bridge.address().port}${endpoint}`);
    if (!response.ok) throw new Error(`Replay bridge returned HTTP ${response.status}`);
    const { version, recordings } = await response.json();
    if (version !== 1) throw new Error('Unknown replay payload version.');
    const contexts = speechCases.map(item => {
      const sample = recordings.find(recording => recording.id === item.recording)
        ?.samples.find(frame => frame.event === item.event);
      if (!sample) throw new Error(`Missing ${item.recording} replay checkpoint ${item.event}.`);
      return sample;
    });
    const transcription = mode === '--wav' ? await transcribe(wavDirectory, checkpoint) : null;
    const results = speechCases.map((item, index) => scoreSpeechCase(item, contexts[index], transcription?.clips[index]));
    const motionRequests = requests.filter(request => request.method !== 'GET' || request.path !== endpoint).length;
    console.log(JSON.stringify({
      version: 1, mode: transcription ? 'wav' : 'typed', host: { platform: process.platform, arch: process.arch },
      transcriber: transcription?.runtime ?? null, modelSha256: transcription?.modelSha256 ?? null,
      modelLoadMs: transcription?.modelLoadMs ?? null, requests, motionRequests, results,
    }, null, 2));
    if (motionRequests || results.some(result => !result.referencePass || result.matchesTyped === false)) process.exitCode = 1;
  } finally {
    await new Promise(resolve => bridge.close(resolve));
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    await main(process.argv.slice(2));
  } catch (error) {
    console.error(error.stderr?.trim() || error.message);
    process.exitCode = 1;
  }
}
