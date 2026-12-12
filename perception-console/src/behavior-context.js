const snapshotAgeMs = 250;
const sensorAgeMs = 100;
const eventLimit = 5;
const epoch = value => Number.isSafeInteger(value) && value >= 0;
const fresh = (stamp, now, age) => epoch(stamp) && epoch(now) && stamp <= now && now - stamp <= age;

function sensor(stampMs, now, unavailable) {
  if (unavailable || !epoch(stampMs)) {
    return { state: 'unknown', evidence: unavailable ?? 'missing', stampMs: null };
  }
  return fresh(stampMs, now, sensorAgeMs)
    ? { state: 'observed', evidence: 'recorded', stampMs }
    : { state: 'unknown', evidence: 'stale', stampMs: null };
}

export function reduceBehavior(previous, { provenance, mission, frame, cursorMs = frame?.stampMs, outcome = null }) {
  const scope = JSON.stringify([provenance.id, provenance.captureSha256, provenance.session, mission?.id]);
  const prior = previous?.scope === scope && previous.cursorMs <= cursorMs && (!previous.supervisor || outcome)
    ? previous : null;
  const matched = frame?.version === 1 && frame.mode === 'SIMULATION' && frame.scenario === provenance.id
    && frame.source === provenance.source && frame.clock === provenance.clock && frame.session === provenance.session
    && frame.frame === provenance.mapFrame && epoch(frame.sourceStampMs);
  const usable = matched && fresh(frame.stampMs, cursorMs, snapshotAgeMs);
  const supervisor = usable && provenance.id === 'crossing-slam' && mission?.mode === 'guarded'
    && outcome?.accepted === true && outcome.status === 6 && outcome.errorCode === 60002
    && outcome.reason === 'LOCAL_INHIBIT_OR_STATUS_LOSS' ? outcome : null;
  const now = usable && !supervisor ? frame.sourceStampMs + cursorMs - frame.stampMs : null;
  const unavailable = supervisor ? 'untimed' : usable ? null : matched ? 'stale' : 'missing';
  const sensors = {
    camera: sensor(frame?.camera?.stampMs, now, unavailable),
    lidar: sensor(frame?.cloud?.points?.length ? frame.cloud.stampMs : null, now, unavailable),
    localization: sensor(frame?.pose?.stampMs, now, unavailable),
  };
  const confirmed = frame?.obstruction?.state === 'confirmed' && sensors.camera.state === 'observed'
    && sensors.lidar.state === 'observed' && frame.obstruction.marker?.stampMs === sensors.camera.stampMs
    && sensors.camera.stampMs === sensors.lidar.stampMs;
  const obstruction = {
    state: confirmed ? 'confirmed' : 'unknown',
    identity: 'unknown',
    evidence: confirmed ? 'confirmed' : unavailable ??
      (frame?.obstruction?.state === 'confirmed' ? 'unavailable' : frame?.obstruction?.state ?? 'missing'),
  };
  const recentEvents = [...(prior?.recentEvents ?? [])];
  let assistance = prior?.assistance ?? null;
  const event = (kind, stamp, incident = `${scope}:${frame.sequence}`) => ({
    id: `${incident}:${kind}`, kind, sourceStampMs: stamp,
  });
  const newSample = usable && !supervisor && frame.sequence !== prior?.sequence;
  if (newSample) {
    if (prior?.sensors.camera.state === 'observed' && sensors.camera.evidence === 'missing') {
      recentEvents.push(event('camera-lost', frame.sourceStampMs));
    } else if (prior?.sensors.camera.evidence === 'missing' && prior.sourceStampMs !== null
      && sensors.camera.state === 'observed') {
      recentEvents.push(event('camera-restored', frame.sourceStampMs));
    }
    if (confirmed && prior?.obstruction.state !== 'confirmed') {
      recentEvents.push(event('obstruction-confirmed', frame.sourceStampMs));
    }
  }
  if (supervisor && !assistance) {
    const incident = `${scope}:${supervisor.sha256}`;
    assistance = { ...event('assistance-requested', null, incident), reason: supervisor.reason };
    recentEvents.push(event('mission-interrupted', null, incident), assistance);
  }
  return {
    scope, cursorMs, provenance,
    site: usable ? frame.site : null,
    sourceStampMs: supervisor || !usable ? null : frame.sourceStampMs,
    sequence: usable ? frame.sequence : null,
    mission: usable && mission ? { ...mission, phase: supervisor ? 'interrupted' : mission.mode } : null,
    sensors, obstruction, supervisor, assistance, recentEvents: recentEvents.slice(-eventLimit),
  };
}

const wording = {
  en: {
    going: place => `I'm headed to ${place}.`,
    planned: place => `The planned destination is ${place}. Goal admission is unknown.`,
    rejected: place => `The planned destination was ${place}. The guarded action rejected the goal.`,
    completed: place => `I reached ${place}. The guarded goal succeeded.`,
    interrupted: place => `I was headed to ${place}. The mission is interrupted.`,
    unknownDestination: 'My destination is unknown.',
    unknownReason: 'The reason for stopping is unknown in this recording.',
    reason: 'The supervisor stopped the mission because of a local inhibit or loss of the status signal.',
    scanOcclusionReason: 'The guarded action aborted because its scan-occlusion status was stale.',
    velocityTimeoutReason: 'The guarded action aborted because Nav2 did not provide its first velocity command in time.',
    noEvents: 'No recent events are available.',
    prompt: 'You can ask “Where are you going?”, “Why did you stop?”, or “What happened just now?”',
    events: {
      'camera-lost': 'The front camera feed went missing.',
      'camera-restored': 'The front camera feed returned.',
      'obstruction-confirmed': 'A route obstruction was confirmed. Its identity is unknown.',
      'obstruction-observation-ended': 'The obstruction is no longer confirmed by the recorded sensor evidence.',
      'mission-interrupted': 'The mission was interrupted by the supervisor.',
      'assistance-requested': 'The mission was interrupted. I requested operator assistance.',
      'goal-requested': 'The guarded goal was requested.',
      'goal-accepted': 'The guarded action accepted the goal.',
      'goal-rejected': 'The guarded action rejected the goal.',
      'scan-frozen': 'The fixture froze the LiDAR scan input.',
      'scan-stale': 'The supervisor reported stale LiDAR scan data.',
      'mission-completed': 'The guarded goal succeeded.',
      'mission-canceled': 'The guarded goal was canceled.',
      'input-restored': 'Scan input was restored. The mission remained idle.',
      'storage-cleared': 'Storage cleared. The interrupted goal stayed stopped.',
      'result-unavailable': 'The fixture ended. The guarded action result is unknown.',
      'supervisor-inhibit': 'The supervisor reported a motion inhibit.',
      'terminal-settle': 'The fixture recorded terminal-settle observations.',
    },
  },
  hi: {
    going: place => `मेरी मंज़िल ${place} है।`,
    planned: place => `तय मंज़िल ${place} है। लक्ष्य की मंज़ूरी की जानकारी उपलब्ध नहीं है।`,
    rejected: place => `तय मंज़िल ${place} थी। सुपरवाइज़र ने लक्ष्य अस्वीकार किया।`,
    completed: place => `मैं ${place} पहुँच गया हूँ। लक्ष्य पूरा हो गया।`,
    interrupted: place => `मेरी मंज़िल ${place} थी। मिशन बीच में रुक गया है।`,
    unknownDestination: 'मुझे अपनी मंज़िल की जानकारी नहीं है।',
    unknownReason: 'इस रिकॉर्डिंग में रुकने का कारण उपलब्ध नहीं है।',
    reason: 'सुपरवाइज़र ने मिशन रोक दिया। स्थानीय रोक लगी या स्थिति का सिग्नल नहीं मिला।',
    scanOcclusionReason: 'स्कैन में रुकावट की स्थिति का डेटा पुराना था, इसलिए नेविगेशन रुक गया।',
    velocityTimeoutReason: 'Nav2 से गति का पहला आदेश समय पर नहीं मिला, इसलिए लक्ष्य रोक दिया गया।',
    noEvents: 'हाल की घटनाओं की जानकारी उपलब्ध नहीं है।',
    unfamiliar: range => `रास्ते में करीब ${range} मीटर दूर एक वस्तु दिख रही है। उसकी पहचान पता नहीं है। मुझे ऑपरेटर की मदद चाहिए।`,
    prompt: 'पूछिए “आप कहाँ जा रहे हैं?”, “आप क्यों रुके?” या “अभी क्या हुआ?”',
    events: {
      'camera-lost': 'सामने के कैमरे का फ़ीड आना बंद हो गया।',
      'camera-restored': 'सामने के कैमरे का फ़ीड फिर आ गया।',
      'obstruction-confirmed': 'रास्ते में रुकावट की पुष्टि हुई। उसकी पहचान मालूम नहीं है।',
      'obstruction-observation-ended': 'रिकॉर्ड किए गए सेंसर डेटा से अब रुकावट की पुष्टि नहीं हो रही है।',
      'mission-interrupted': 'सुपरवाइज़र ने मिशन रोक दिया।',
      'assistance-requested': 'मिशन रुक गया। मैंने ऑपरेटर से मदद माँगी है।',
      'goal-requested': 'सुपरवाइज़र से लक्ष्य का अनुरोध किया गया।',
      'goal-accepted': 'सुपरवाइज़र ने लक्ष्य स्वीकार किया।',
      'goal-rejected': 'सुपरवाइज़र ने लक्ष्य अस्वीकार किया।',
      'scan-frozen': 'सिमुलेशन में LiDAR स्कैन की नई जानकारी रोक दी गई।',
      'scan-stale': 'सुपरवाइज़र ने बताया कि LiDAR स्कैन का डेटा पुराना है।',
      'mission-completed': 'लक्ष्य पूरा हो गया।',
      'mission-canceled': 'लक्ष्य रद्द कर दिया गया।',
      'input-restored': 'स्कैन फिर मिलने लगा। मिशन रुका रहा।',
      'storage-cleared': 'स्टोरेज की रुकावट हट गई। रुका हुआ लक्ष्य फिर शुरू नहीं हुआ।',
      'result-unavailable': 'सिमुलेशन खत्म हुआ। लक्ष्य के नतीजे की जानकारी उपलब्ध नहीं है।',
      'supervisor-inhibit': 'सुपरवाइज़र ने गति पर रोक की सूचना दी।',
      'terminal-settle': 'सिमुलेशन ने लक्ष्य खत्म होने के बाद की स्थिति दर्ज की।',
    },
  },
  hinglish: {
    going: place => `Mujhe ${place} jaana hai.`,
    planned: place => `Planned destination ${place} hai. Goal accept hua ya nahi, pata nahi hai.`,
    rejected: place => `Planned destination ${place} thi. Supervisor ne goal reject kiya.`,
    completed: place => `Main ${place} pahunch gaya. Goal complete ho gaya.`,
    interrupted: place => `Mujhe ${place} jaana tha. Mission ruk gaya hai.`,
    unknownDestination: 'Abhi destination ki jaankari nahi hai.',
    unknownReason: 'Is recording mein rukne ka reason pata nahi hai.',
    reason: 'Supervisor ne mission rok diya. Ya to local inhibit laga ya status signal nahi mila.',
    scanOcclusionReason: 'Scan-occlusion status stale tha, isliye guarded action abort ho gaya.',
    velocityTimeoutReason: 'Nav2 ka pehla velocity command time par nahi mila, isliye goal abort ho gaya.',
    noEvents: 'Koi recent event available nahi hai.',
    unfamiliar: range => `Mere raaste mein karib ${range} meter door ek object hai. Uski pehchaan pata nahi hai. Mujhe operator ki madad chahiye.`,
    prompt: 'Poochhiye “Tum kahan ja rahe ho?”, “Aap kyun ruke?” ya “Abhi kya hua?”',
    events: {
      'camera-lost': 'Front camera feed gayab ho gaya.',
      'camera-restored': 'Front camera feed wapas aa gaya.',
      'obstruction-confirmed': 'Route par obstruction confirm hua. Uski pehchaan pata nahi hai.',
      'obstruction-observation-ended': 'Recorded sensor data se ab obstruction confirm nahi ho raha hai.',
      'mission-interrupted': 'Supervisor ne mission rok diya.',
      'assistance-requested': 'Mission ruk gaya. Maine operator se help maangi hai.',
      'goal-requested': 'Guarded goal ki request bheji gayi.',
      'goal-accepted': 'Supervisor ne goal accept kiya.',
      'goal-rejected': 'Supervisor ne goal reject kiya.',
      'scan-frozen': 'Simulation ne LiDAR scan input freeze kiya.',
      'scan-stale': 'Supervisor ne bataya ki LiDAR scan data stale hai.',
      'mission-completed': 'Guarded goal complete ho gaya.',
      'mission-canceled': 'Guarded goal cancel ho gaya.',
      'input-restored': 'Scan input wapas aa gaya. Mission resume nahi hua.',
      'storage-cleared': 'Storage clear ho gaya. Purana goal resume nahi hua.',
      'result-unavailable': 'Simulation khatam ho gaya. Guarded action ka result pata nahi hai.',
      'supervisor-inhibit': 'Supervisor ne motion inhibit report kiya.',
      'terminal-settle': 'Simulation ne goal khatam hone ke baad ki readings record ki.',
    },
  },
};

const questions = {
  en: {
    destination: ['where are you going', 'where are you headed', 'what is your destination', 'whats your destination'],
    reason: ['why did you stop', 'why are you waiting', 'why are you stopped'],
    recent: ['what happened just now', 'what just happened', 'what happened'],
  },
  hi: {
    destination: ['आप कहाँ जा रहे हैं', 'तुम कहाँ जा रहे हो', 'आप कहां जा रहे हैं', 'तुम कहां जा रहे हो', 'आपकी मंज़िल क्या है'],
    reason: ['आप क्यों रुके', 'तुम क्यों रुके', 'आप क्यों रुके हैं', 'आप क्यों रुक गए', 'आप इंतज़ार क्यों कर रहे हैं'],
    recent: ['अभी क्या हुआ', 'अभी अभी क्या हुआ', 'क्या हुआ'],
  },
  hinglish: {
    destination: ['tum kahan ja rahe ho', 'aap kahan ja rahe hain', 'kahan ja rahe ho', 'kidhar ja rahe ho', 'destination kya hai', 'आपका destination क्या है'],
    reason: ['aap kyun ruke', 'tum kyun ruke', 'kyun ruk gaye', 'kyu ruk gaye', 'aap kyun wait kar rahe ho', 'आप क्यों रुके हो'],
    recent: ['abhi kya hua', 'abhi abhi kya hua', 'kya hua abhi', 'abhi recently kya hua'],
  },
};

const normalize = text => text.normalize('NFKC').toLowerCase()
  .replace(/[’']/g, '').replace(/[^\p{L}\p{M}\p{N}]+/gu, ' ').trim();
const intents = new Map(Object.entries(questions).flatMap(([lang, entries]) =>
  Object.entries(entries).flatMap(([intent, aliases]) => aliases.map(alias => [normalize(alias), { lang, intent }]))));

export function supervisorExplanation(record, lang = 'en') {
  const copy = wording[lang];
  if (record?.supervisor?.reason === 'LOCAL_INHIBIT_OR_STATUS_LOSS') return copy.reason;
  if (record?.supervisor?.reason === 'SCAN_OCCLUSION_STALE') return copy.scanOcclusionReason;
  if (record?.supervisor?.reason === 'INITIAL_NAV2_VELOCITY_TIMEOUT') return copy.velocityTimeoutReason;
  if (record?.supervisor?.status === 4) return copy.completed(record.mission.destination[lang]);
  if (record?.healthReason === 'SCAN_STALE') return copy.events['scan-stale'];
  return copy.unknownReason;
}

export function behaviorEventText(event, lang = 'en') {
  return event ? wording[lang].events[event.kind] : wording[lang].noEvents;
}

export function answerQuestion(record, question, replyLanguage) {
  const detected = intents.get(normalize(question)) ??
    { lang: /\p{Script=Devanagari}/u.test(question) ? 'hi' : 'en', intent: 'help' };
  const { intent } = detected;
  const lang = replyLanguage ?? detected.lang;
  const copy = wording[lang];
  let text = copy.prompt;
  if (intent === 'destination') {
    const place = record?.mission?.destination[lang];
    const phase = record?.mission?.phase;
    const response = {
      planned: copy.planned, rejected: copy.rejected, interrupted: copy.interrupted, completed: copy.completed,
    }[phase] ?? copy.going;
    text = place ? response(place) : copy.unknownDestination;
  } else if (intent === 'reason') {
    text = supervisorExplanation(record, lang);
  } else if (intent === 'recent') {
    const incident = record?.cameraEvidence && record.assistance?.operatorEvent;
    text = incident
      ? copy.unfamiliar?.(incident.observation.first.rangeM.toFixed(1)) ?? incident.text
      : behaviorEventText(record?.recentEvents.at(-1), lang);
  }
  return { lang, text };
}

export function answerOperatorQuestion(record, question) {
  return answerQuestion(record, question, 'en');
}
