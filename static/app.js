const $ = id => document.getElementById(id);
const form = $('videoForm');
let result = null;
let activeTab = 'overview';
let pending = false;

const illustrative = [
  [0, "Making good use of time begins with choosing a clear priority.", "يبدأ استخدام الوقت جيدًا بتحديد أولوية واضحة."],
  [34, "Write down one important task before opening your messages.", "دوّن مهمة مهمة واحدة قبل فتح رسائلك."],
  [82, "Protect a quiet block of time for sustained attention.", "خصص فترة هادئة للتركيز المستمر."],
  [145, "Take a meaningful break when your attention starts to fade.", "خذ استراحة مفيدة عندما يبدأ انتباهك بالتراجع."],
  [219, "Review what worked at the end of the day, and adjust tomorrow's plan.", "راجع ما نجح في نهاية اليوم وعدّل خطة الغد."],
  [278, "Small changes, repeated consistently, can produce meaningful progress.", "يمكن للتغييرات الصغيرة المتكررة أن تحقق تقدمًا ملحوظًا."]
];

function showOnly(id) {
  for (const state of ['emptyState','loadingState','errorState','resultContent']) {
    $(state).hidden = state !== id;
  }
  $('readyStatus').hidden = id !== 'emptyState';
  $('newButton').hidden = id === 'emptyState' || id === 'loadingState';
}

function stamp(seconds) {
  const n = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(n / 3600);
  const m = Math.floor(n % 3600 / 60);
  const s = n % 60;
  return (h ? String(h).padStart(2,'0') + ':' : '') +
    String(m).padStart(2,'0') + ':' + String(s).padStart(2,'0');
}

function make(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value !== undefined) element.textContent = value;
  return element;
}

function timestamp(seconds) {
  const node = make(result.url ? 'a' : 'span', 'timestamp', stamp(seconds));
  if (result.url) {
    const url = new URL(result.url);
    url.searchParams.set('t', String(Math.max(0, Math.floor(seconds))));
    node.href = url.href;
    node.target = '_blank';
    node.rel = 'noopener noreferrer';
    node.title = 'Open video at ' + stamp(seconds);
  }
  return node;
}

function scrollResults() {
  $('results').scrollIntoView({behavior:'smooth', block:'start'});
}

function formatCost(value) {
  const number = Number(value || 0);
  return number === 0 ? '0.00' : number.toFixed(6);
}

function render(next) {
  result = next;
  activeTab = 'overview';
  $('sourceLabel').textContent = next.example ? 'Illustrative example' : next.source;
  $('languageLabel').textContent = next.language === 'ar' ? 'Arabic output' : 'English output';
  $('videoTitle').textContent = next.title;
  $('videoTitle').dir = next.language === 'ar' && next.example ? 'rtl' : 'auto';
  $('videoLink').replaceChildren();
  if (next.example) {
    $('videoLink').textContent = 'Original sample content — not a processed YouTube video.';
  } else if (next.url) {
    const link = make('a', '', 'Open original YouTube video ↗');
    link.href = next.url; link.target = '_blank'; link.rel = 'noopener noreferrer';
    $('videoLink').append(link);
  } else {
    $('videoLink').textContent = 'User-provided timestamped text';
  }
  $('warningBox').hidden = !next.warnings?.length;
  $('warningBox').textContent = (next.warnings || []).join(' ');
  $('timeLabel').textContent = next.example ? 'Example · not processed' :
    (next.cached ? 'Cache hit · ' : 'Processed in ') + next.processing_time.toFixed(3) + ' s';
  $('costLabel').textContent = next.example ? 'No API usage' :
    'Est. $' + formatCost(next.cost.usd) + ' · AED ' + formatCost(next.cost.aed) +
    (next.cost.provisional ? ' (provisional)' : '');
  $('downloadButton').hidden = !!next.example;
  showOnly('resultContent');
  drawTab('overview');
  scrollResults();
}

function section(title, icon) {
  const item = make('div', 'section-heading');
  item.append(make('span', '', icon), make('h3', '', title));
  return item;
}

function drawTab(tab) {
  if (!result) return;
  activeTab = tab;
  const panel = $('panel');
  panel.replaceChildren();
  document.querySelectorAll('.tab').forEach(button => {
    const active = button.dataset.tab === tab;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', String(active));
  });
  const arabic = tab === 'transcript' ? false : result.language === 'ar';
  panel.dir = arabic ? 'rtl' : 'ltr';

  if (tab === 'overview') {
    if (!result.summary) {
      panel.append(make('p','unavailable','Summary unavailable. You can still view the original transcript.'));
      return;
    }
    const summarySection = make('div','summary-section');
    summarySection.append(section(arabic ? 'ملخص سريع' : 'The short version','✧'));
    summarySection.append(make('p','summary-text',result.summary.summary));
    panel.append(summarySection);
    panel.append(section(arabic ? 'أهم النقاط' : 'Key takeaways','☷'));
    const rows = make('div','rows');
    for (const [i, point] of (result.summary.key_points || []).entries()) {
      const row = make('div','row-text');
      row.append(make('span','point-number',String(i+1).padStart(2,'0')),make('p','',point.text),timestamp(point.timestamp));
      rows.append(row);
    }
    panel.append(rows);
  } else {
    const segments = tab === 'transcript' ? result.transcript : result.translation;
    if (!segments?.length) {
      panel.append(make('p','unavailable','This result is not available.'));
      return;
    }
    const rows = make('div','rows');
    for (const segment of segments) {
      const row = make('div','row-text');
      const text = make('p','',segment.text); text.dir = 'auto';
      row.append(timestamp(segment.start), text);
      rows.append(row);
    }
    panel.append(rows);
  }
}

function example() {
  if (pending) return;
  const language = $('language').value;
  const ar = language === 'ar';
  render({
    example:true, language, url:null, source:'Illustrative example', warnings:[],
    title:ar ? 'خطوات صغيرة، أثر مستمر' : 'Small steps, lasting focus',
    transcript:illustrative.map(([start,text])=>({start,text,duration:0})),
    translation:illustrative.map(([start,text,arabic])=>({start,text:ar?arabic:text,duration:0})),
    summary:{
      summary: ar ? 'يتناول هذا المثال كيف تساعد الأولويات الواضحة وفترات التركيز والاستراحات المقصودة على تحسين استخدام الوقت. التقدم الحقيقي ينتج عن خطوات صغيرة قابلة للاستمرار، مع مراجعة ما يعمل وتعديل الخطة تدريجيًا.' :
        'This example explores a practical approach to using time well: choose one clear priority, protect your attention, and take breaks that help you return refreshed. Reflecting on what worked and making small, consistent changes can lead to sustainable progress.',
      key_points:illustrative.map(([timestamp,text,arabic])=>({timestamp,text:ar?arabic:text}))
    }
  });
}

function setPending(value) {
  pending = value;
  $('generateButton').disabled = value;
  $('generateButton').querySelector('span').textContent = value ? 'Processing…' : 'Generate insights';
  $('exampleButton').disabled = value;
  $('emptyExample').disabled = value;
}

async function jsonResponse(response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The request failed.');
  return data;
}

async function submit(event) {
  event.preventDefault();
  if (pending) return;
  $('formError').hidden = true;
  const url = $('url').value.trim();
  const transcript = $('manualTranscript').value.trim();
  if (!url && !transcript) {
    $('formError').textContent = 'Enter a YouTube URL or paste a timestamped transcript.';
    $('formError').hidden = false;
    return;
  }
  setPending(true);
  showOnly('loadingState');
  $('phaseText').textContent = 'Checking your request…';
  scrollResults();
  try {
    let data = await jsonResponse(await fetch('/api/jobs',{
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({url, language:$('language').value, transcript})
    }));
    if (data.status === 'completed') {
      render(data.result);
      return;
    }
    const jobId = data.job_id;
    if (!jobId) throw new Error('No processing job was returned.');
    while (true) {
      $('phaseText').textContent = data.phase || 'Processing your video…';
      await new Promise(resolve=>setTimeout(resolve,1300));
      data = await jsonResponse(await fetch('/api/jobs/'+encodeURIComponent(jobId)));
      if (data.status === 'completed') { render(data.result); break; }
      if (data.status === 'failed') throw new Error(data.error || 'Processing failed.');
    }
  } catch(error) {
    $('errorText').textContent = error.message || 'Please try again.';
    showOnly('errorState');
  } finally {
    setPending(false);
  }
}

function clear() {
  if (pending) return;
  result = null;
  form.reset();
  $('formError').hidden = true;
  $('transcriptDetails').open = false;
  showOnly('emptyState');
  window.scrollTo({top:0,behavior:'smooth'});
  $('url').focus({preventScroll:true});
}

function copyText() {
  if (!result) return;
  let content;
  if (activeTab === 'overview') {
    if (!result.summary) return;
    content = result.summary.summary + '\n\n' +
      result.summary.key_points.map(p=>'['+stamp(p.timestamp)+'] '+p.text).join('\n');
  } else {
    const segments = activeTab === 'transcript' ? result.transcript : result.translation;
    if (!segments) return;
    content = segments.map(s=>'['+stamp(s.start)+'] '+s.text).join('\n');
  }
  navigator.clipboard.writeText(content).then(()=>{
    $('toast').textContent = 'Copied to clipboard';
    $('toast').hidden = false;
    setTimeout(()=>$('toast').hidden=true,1900);
  }).catch(()=>{ $('toast').textContent='Clipboard unavailable'; $('toast').hidden=false; setTimeout(()=>$('toast').hidden=true,1900); });
}

function download() {
  if (!result || result.example) return;
  const blob = new Blob([JSON.stringify(result,null,2)],{type:'application/json'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = (result.video_id || 'transcript') + '-' + result.language + '.json';
  a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
}

form.addEventListener('submit',submit);
$('exampleButton').addEventListener('click',example);
$('emptyExample').addEventListener('click',example);
$('newButton').addEventListener('click',clear);
$('retryButton').addEventListener('click',clear);
$('copyButton').addEventListener('click',copyText);
$('downloadButton').addEventListener('click',download);
document.querySelectorAll('.tab').forEach(button=>button.addEventListener('click',()=>drawTab(button.dataset.tab)));
$('helpButton').addEventListener('click',()=>$('helpDialog').showModal());
$('closeHelp').addEventListener('click',()=>$('helpDialog').close());
