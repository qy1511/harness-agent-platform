const state = {
  view: 'chat',
  mode: 'chat',
  conversationId: null,
  messages: [],
  conversations: [],
  knowledgeId: 'kb-engineering',
  skillId: null,
  userId: 'user-qiu',
  tenant: 'tenant-acme',
  role: 'owner',
  tasks: [],
  artifacts: [],
  skills: [],
  audit: [],
  config: { configured: false, provider: 'none', model: '' },
  fileNames: [],
  fileIds: [],
  sending: false,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

function headers() {
  return {
    'Content-Type': 'application/json',
    'X-Demo-User': state.userId,
    'X-Demo-Tenant': state.tenant,
  };
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { ...headers(), ...(options.headers || {}) },
  });
  if (!response.ok) {
    let message = `请求失败 (${response.status})`;
    try {
      const detail = await response.json();
      message = detail.detail || detail.error || message;
    } catch {
      const body = await response.text();
      if (body) message = body;
    }
    throw new Error(message);
  }
  return response.json();
}

function toast(message) {
  const element = $('#toast');
  element.textContent = message;
  element.classList.add('show');
  window.setTimeout(() => element.classList.remove('show'), 2800);
}

function title(text) {
  $('#viewTitle').textContent = text;
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;',
  })[character]);
}

function nav(view) {
  state.view = view;
  $$('.nav button').forEach((button) => button.classList.toggle('active', button.dataset.view === view));
  const views = {
    chat: renderChat,
    tasks: renderTasks,
    skills: renderSkills,
    'installed-skills': renderInstalledSkills,
    knowledge: renderKnowledge,
    files: renderFiles,
    admin: renderAdmin,
    audit: renderAudit,
  };
  (views[view] || renderChat)();
}

async function switchWorkspace() {
  state.userId = state.userId === 'user-qiu' ? 'user-demo' : 'user-qiu';
  state.tenant = state.userId === 'user-qiu' ? 'tenant-acme' : 'tenant-lab';
  state.conversationId = null;
  state.messages = [];
  state.fileNames = [];
  state.fileIds = [];
  try {
    await load();
    toast(`已切换到${state.userId === 'user-qiu' ? '星云制造' : '智协实验室'}演示工作区`);
  } catch (error) {
    toast(`切换工作区失败：${error.message}`);
  }
}

function renderChat() {
  title('工作台');
  $('#view').innerHTML = `
    <div class="chat-layout">
      <section class="chat-card">
        <div class="chat-head">
          <div><b>新建对话</b><span class="tag" style="margin-left:8px">BFF 已连接</span></div>
          <div class="mode-toggle" role="group" aria-label="执行模式">
            <button class="${state.mode === 'chat' ? 'active' : ''}" onclick="setMode('chat')">Chat</button>
            <button class="${state.mode === 'agent' ? 'active' : ''}" onclick="setMode('agent')">Agent</button>
          </div>
        </div>
        <div class="messages" id="messages">
          ${state.messages.length ? state.messages.map(msgHtml).join('') : `
            <div class="welcome">
              <div class="welcome-mark">✦</div>
              <h2>今天想完成什么任务？</h2>
              <p>可以直接对话，也可以开启 Agent 模式，让平台结合知识库和可用工具完成多步骤任务。</p>
              <div class="quick-grid">
                <button class="quick" onclick="quick('根据企业制度生成一份安全检查清单')"><b>制度检查</b><span>结合知识库生成检查清单</span></button>
                <button class="quick" onclick="quick('分析这份项目周报并提取风险与待办')"><b>项目分析</b><span>提取风险、结论与待办</span></button>
                <button class="quick" onclick="quick('把复杂需求拆成可执行的研发任务')"><b>任务拆解</b><span>让 Agent 规划并执行任务</span></button>
                <button class="quick" onclick="quick('总结文档并生成一份汇报提纲')"><b>文档总结</b><span>输出结构化成果</span></button>
              </div>
            </div>`}
        </div>
        <div class="composer">
          <div class="composer-box">
            <textarea id="prompt" aria-label="消息内容" placeholder="输入问题，或描述一个需要 Agent 完成的任务…"></textarea>
            <div class="composer-row">
              <div class="tools">
                <button class="pill ${state.knowledgeId ? 'active' : ''}" onclick="toggleKnowledge()">⌬ 知识库</button>
                <select class="small skill-select" id="skill" aria-label="Agent 技能" title="Agent 技能" onchange="state.skillId=this.value">
                  ${state.skills.filter((skill) => skill.installed).length
                    ? state.skills.filter((skill) => skill.installed).map((skill) => `<option value="${escapeHtml(skill.id)}" ${state.skillId === skill.id || (!state.skillId && skill.id === 'skill-report') ? 'selected' : ''}>${escapeHtml(skill.name)}</option>`).join('')
                    : '<option value="">没有已安装的 Skill</option>'}
                </select>
                <select class="small" id="model" aria-label="模型" title="模型">
                  <option>${escapeHtml(state.config.model || '请先配置模型服务')}</option>
                </select>
                <button class="pill" onclick="chooseFile()">▧ 添加文件</button>
                <span class="tag" id="attachedFiles" ${state.fileNames.length ? '' : 'hidden'}>${state.fileNames.map(escapeHtml).join('、')}</span>
              </div>
              <button class="send" id="sendButton" aria-label="发送" title="发送" onclick="send()">➤</button>
            </div>
          </div>
        </div>
      </section>
      <aside class="context-panel">
        <div class="panel">
          <h3>本轮运行上下文</h3>
          <div class="context-list">
            <div class="context-item"><span>租户</span><b id="ctxTenant">${escapeHtml($('#tenantName')?.textContent || '当前工作区')}</b></div>
            <div class="context-item"><span>运行链</span><b>${state.mode === 'chat' ? 'Chat Worker' : 'Harness Agent'}</b></div>
            <div class="context-item"><span>知识库</span><b>${state.knowledgeId ? '企业工程规范库' : '关闭'}</b></div>
            <div class="context-item"><span>模型</span><b>${state.config.configured ? escapeHtml(state.config.model || state.config.provider) : '尚未配置'}</b></div>
            <div class="context-item"><span>演示角色</span><b>${state.role === 'owner' ? 'Owner' : 'Member'}</b></div>
          </div>
        </div>
        <div class="panel">
          <h3>最近 Agent 任务</h3>
          <div id="sideTasks">${state.tasks.length ? state.tasks.slice(0, 3).map((task) => `
            <div class="context-item"><span>${escapeHtml(task.title)}</span><b class="status ${escapeHtml(task.status)}">${escapeHtml(task.stage || task.status)}</b></div>`).join('') : '<div style="color:var(--muted);font-size:11px">任务完成后会显示在这里。</div>'}</div>
        </div>
        <div class="panel">
          <h3>最近对话</h3>
          <div class="conversation-list">${state.conversations.length ? state.conversations.slice(0, 5).map((conversation) => `
            <button class="conversation-link ${conversation.id === state.conversationId ? 'active' : ''}" onclick="openConversation('${encodeURIComponent(conversation.id)}')">
              <b>${escapeHtml(conversation.title || '未命名对话')}</b><small>${escapeHtml((conversation.updated_at || '').replace('T', ' ').slice(0, 16))}</small>
            </button>`).join('') : '<div class="empty-mini">发送一条 Chat 后会保存在这里。</div>'}</div>
        </div>
        <div class="panel">
          <h3>模型服务</h3>
          <p>${state.config.configured
            ? `已配置 ${escapeHtml(state.config.provider)}，模型 ${escapeHtml(state.config.model || '默认模型')}。连接状态可用下方按钮检查。`
            : '本地 Agent 当前可直接运行。需要真实模型回答时，再按 README 配置 API 地址、模型名称和密钥。'}</p>
          <button class="btn model-test" onclick="testModelConfig()" ${state.config.configured ? '' : 'disabled'}>${state.config.configured ? '测试连接' : '配置后测试连接'}</button>
        </div>
      </aside>
    </div>`;
  $('#prompt').addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') send();
  });
}

function msgHtml(message) {
  const content = escapeHtml(message.content).replace(/\n/g, '<br>');
  const sources = message.sources?.length ? `
    <div class="source-box"><b>⌬ 检索来源 · ${message.sources.length}</b>
      ${message.sources.map((source) => `<div class="source"><strong>${escapeHtml(source.title)}</strong><br>${escapeHtml(source.snippet)}</div>`).join('')}
    </div>` : '';
  const run = message.run ? agentRunHtml(message.run) : '';
  return `<div class="msg"><div class="avatar ${message.role === 'user' ? 'user' : 'ai'}">${message.role === 'user' ? '丘' : '智'}</div>
    <div class="bubble"><div class="meta">${message.role === 'user' ? '你' : '智协 Agent'}</div>
      <div class="${message.role === 'user' ? 'bubble user-text' : ''}">${content}</div>${sources}${run}
    </div></div>`;
}

function agentRunHtml(run) {
  const trace = Array.isArray(run.trace) ? run.trace : [];
  const artifact = run.artifact;
  const task = run.task || {};
  const traceHtml = trace.map((item) => {
    const label = typeof item === 'string' ? item : (item.label || item.message || item.name || JSON.stringify(item));
    return `<div class="step done"><i>✓</i>${escapeHtml(label)}</div>`;
  }).join('');
  const artifactHtml = artifact?.id ? `<div class="artifact"><span>▧ ${escapeHtml(artifact.name || '任务产物')}</span><button class="btn" onclick="download('${encodeURIComponent(artifact.id)}')">下载文件</button></div>` : '';
  return `<div class="run-card">
    <div class="run-title"><b>Agent 执行记录</b><span class="status completed">${escapeHtml(run.execution_mode || 'completed')}</span></div>
    ${task.id ? `<div class="source">运行 ID ${escapeHtml(task.id.slice(0, 8))}</div>` : ''}
    <div class="steps">${traceHtml || '<div class="step done"><i>✓</i>模型已完成本次响应</div>'}</div>
    ${artifactHtml}
  </div>`;
}

function setMode(mode) {
  state.mode = mode;
  renderChat();
}

function toggleKnowledge() {
  state.knowledgeId = state.knowledgeId ? null : 'kb-engineering';
  renderChat();
}

function quick(prompt) {
  $('#prompt').value = prompt;
  state.mode = 'agent';
  renderChat();
  $('#prompt').value = prompt;
  send();
}

async function send() {
  const input = $('#prompt');
  const message = input.value.trim();
  if (!message || state.sending) return;
  const attachedFiles = state.fileIds.length > 0;
  if (attachedFiles && state.mode !== 'agent') {
    state.mode = 'agent';
    toast('检测到附件，已切换到 Agent 模式读取文件');
  }
  const useAgent = state.mode === 'agent';
  state.sending = true;
  state.messages.push({ role: 'user', content: message });
  renderChat();
  $('#sendButton').disabled = true;
  $('#sendButton').textContent = '…';
  try {
    if (useAgent) {
      const run = await api('/api/agent/run', {
        method: 'POST',
        body: JSON.stringify({
          prompt: message,
          title: message.slice(0, 48),
          skill_id: state.skillId || ($('#skill')?.value || null),
          file_names: [...state.fileNames],
          file_ids: [...state.fileIds],
          knowledge_id: state.knowledgeId,
        }),
      });
      const result = typeof run.result === 'string' ? run.result : JSON.stringify(run.result, null, 2);
      state.tasks = [run.task, ...state.tasks.filter((task) => task.id !== run.task?.id)].filter(Boolean);
      if (run.artifact?.id) state.artifacts.unshift(run.artifact);
      state.messages.push({ role: 'assistant', content: result || 'Agent 已完成任务。', run });
      state.fileNames = [];
      state.fileIds = [];
    } else {
      const response = await api('/api/chat', {
        method: 'POST',
        body: JSON.stringify({
          conversation_id: state.conversationId,
          message,
          mode: 'chat',
          model: state.config.model || $('#model')?.value,
          knowledge_id: state.knowledgeId,
          file_names: [...state.fileNames],
        }),
      });
      state.conversationId = response.conversation_id;
      state.messages.push({ role: 'assistant', content: response.message, sources: response.sources });
      state.conversations = await api('/api/conversations').catch(() => state.conversations);
      state.fileNames = [];
      state.fileIds = [];
    }
  } catch (error) {
    state.messages.push({ role: 'assistant', content: `执行失败：${error.message}` });
    toast(`${state.config.configured ? '模型 Agent' : '本地 Agent'}执行失败：${error.message}`);
  } finally {
    state.sending = false;
    renderChat();
    $('#messages').scrollTop = $('#messages').scrollHeight;
  }
}

async function load() {
  const [me, conversations, tasks, artifacts, skills, config] = await Promise.all([
    api('/api/me'), api('/api/conversations'), api('/api/tasks'), api('/api/artifacts'), api('/api/skills'),
    api('/api/config').catch(() => ({ configured: false, provider: 'none', model: '' })),
  ]);
  $('#tenantName').textContent = me.tenant.name;
  $('#userName').textContent = me.name;
  $('#userRole').textContent = me.role === 'owner' ? 'Workspace Owner' : 'Workspace Member';
  $('#userAvatar').textContent = me.name.slice(0, 1);
  $('#userChip').textContent = me.name.slice(0, 2).toUpperCase();
  state.role = me.role;
  state.conversations = conversations;
  state.tasks = tasks;
  state.artifacts = artifacts;
  state.skills = skills;
  state.config = config;
  const badge = $('#providerStatus');
  if (badge) {
    badge.classList.toggle('pending', !config.configured);
    badge.innerHTML = `<i></i>${config.configured ? `${escapeHtml(config.provider || '模型已配置')}` : '本地 Agent 可运行'}`;
    badge.title = config.configured ? `已配置 ${config.provider} · ${config.model || '默认模型'}，可在工作台测试连接` : '本地演示 Agent 可直接使用，真实模型可选配置';
  }
  if (state.view === 'chat') renderChat();
  else nav(state.view);
}

function renderTasks() {
  title('Agent 任务');
  $('#view').innerHTML = `<div class="page"><h2>Agent 任务</h2><p class="page-sub">任务由 Agent 请求直接执行，结束后在这里保留任务状态和执行编号。</p>
    <div class="stat-row"><div class="stat"><small>执行中</small><b>${state.tasks.filter((task) => task.status === 'running').length}</b></div>
      <div class="stat"><small>已完成</small><b>${state.tasks.filter((task) => task.status === 'completed').length}</b></div>
      <div class="stat"><small>失败</small><b>${state.tasks.filter((task) => task.status === 'failed').length}</b></div>
      <div class="stat"><small>任务总数</small><b>${state.tasks.length}</b></div></div>
    <table class="table"><thead><tr><th>任务</th><th>阶段</th><th>状态</th><th>运行 ID</th><th>更新时间</th></tr></thead><tbody>
      ${state.tasks.length ? state.tasks.map((task) => `<tr><td><b>${escapeHtml(task.title)}</b><br><small>${escapeHtml(task.id.slice(0, 8))}</small></td>
        <td>${escapeHtml(task.stage || 'completed')}</td><td><span class="status ${escapeHtml(task.status)}">${escapeHtml(task.status)}</span></td>
        <td>${escapeHtml(task.id.slice(0, 8))}</td><td>${escapeHtml(task.updated_at || task.created_at || '')}</td></tr>`).join('') : '<tr><td colspan="5">暂无任务</td></tr>'}
      </tbody></table></div>`;
}

async function openConversation(encodedId) {
  try {
    const conversationId = decodeURIComponent(encodedId);
    const rows = await api(`/api/conversations/${encodeURIComponent(conversationId)}/messages`);
    state.conversationId = conversationId;
    state.mode = 'chat';
    state.messages = rows.map((row) => ({
      role: row.role,
      content: row.content,
      sources: row.meta?.sources || [],
    }));
    renderChat();
    $('#messages').scrollTop = $('#messages').scrollHeight;
  } catch (error) {
    toast(`无法打开历史对话：${error.message}`);
  }
}

async function testModelConfig() {
  if (!state.config.configured) {
    toast('请先按 README 配置模型地址和名称');
    return;
  }
  try {
    const result = await api('/api/config/test', { method: 'POST' });
    toast(`连接成功：${result.provider} · ${result.model}`);
  } catch (error) {
    toast(`模型连接失败：${error.message}`);
  }
}

async function renderSkills() {
  title('Skill 商店');
  state.skills = await api('/api/skills');
  $('#view').innerHTML = `<div class="page"><h2>Skill 商店</h2><p class="page-sub">查看并启用 Agent 可用的任务技能。</p><div class="cards">${state.skills.map((skill) => `
    <div class="card skill-card"><div class="card-top"><div class="skill-icon">✦</div><div><h3>${escapeHtml(skill.name)}</h3><span class="tag">v${escapeHtml(skill.version)}</span></div></div>
      <p>${escapeHtml(skill.summary)}</p><button class="btn ${skill.installed ? '' : 'primary'}" onclick="toggleSkill('${escapeHtml(skill.id)}')">${skill.installed ? '✓ 已安装' : '＋ 安装 Skill'}</button></div>`).join('')}</div></div>`;
}

function renderInstalledSkills() {
  title('已添加 Skill');
  const installed = state.skills.filter((skill) => skill.installed);
  $('#view').innerHTML = `<div class="page"><h2>已添加 Skill</h2><p class="page-sub">这些技能可供 Agent 选择和调用。</p><div class="cards">${installed.length ? installed.map((skill) => `
    <div class="card skill-card"><div class="card-top"><div class="skill-icon">✦</div><div><h3>${escapeHtml(skill.name)}</h3><span class="tag">v${escapeHtml(skill.version)}</span></div></div>
      <p>${escapeHtml(skill.summary)}</p><button class="btn" onclick="toggleSkill('${escapeHtml(skill.id)}')">卸载 Skill</button></div>`).join('') : '<div class="card">暂无已添加 Skill，请先到 Skill 商店安装能力。</div>'}</div></div>`;
}

async function toggleSkill(id) {
  try {
    const skill = await api(`/api/skills/${encodeURIComponent(id)}/toggle`, { method: 'POST' });
    state.skills = state.skills.map((item) => item.id === id ? skill : item);
    if (!skill.installed && state.skillId === id) state.skillId = null;
    toast(skill.installed ? 'Skill 已安装' : 'Skill 已卸载');
    state.view === 'installed-skills' ? renderInstalledSkills() : renderSkills();
  } catch (error) { toast(error.message); }
}

async function renderKnowledge() {
  title('我的知识库');
  const list = await api('/api/rag/configs');
  $('#view').innerHTML = `<div class="page"><h2>我的知识库</h2><p class="page-sub">当前演示检索器可以展示工作区资料召回。可在对话输入区切换知识库使用状态。</p><div class="cards">${list.map((knowledge) => `
    <div class="card"><div class="card-top"><div class="skill-icon">⌬</div><div><h3>${escapeHtml(knowledge.name)}</h3><span class="tag">${knowledge.status === 'synced' ? '已同步' : '待同步'}</span></div></div>
      <p>${escapeHtml(knowledge.description)}</p><div style="margin-top:16px;color:var(--muted);font-size:10px">${escapeHtml(knowledge.docs)} 个文档</div>
      <button class="btn" style="margin-top:13px" onclick="testRag('${escapeHtml(knowledge.id)}')">测试检索</button></div>`).join('')}</div></div>`;
}

async function testRag(id) {
  const query = window.prompt('输入检索问题', '多租户如何隔离？');
  if (!query) return;
  try {
    const response = await api('/api/rag/search', { method: 'POST', body: JSON.stringify({ query, knowledge_id: id }) });
    toast(`检索完成，命中 ${response.hits.length} 个来源`);
  } catch (error) { toast(error.message); }
}

function chooseFile() { $('#filePicker').click(); }

async function uploadSelectedFile(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  const form = new FormData();
  form.append('file', file);
  try {
    const response = await fetch('/api/files', {
      method: 'POST',
      headers: { 'X-Demo-User': state.userId, 'X-Demo-Tenant': state.tenant },
      body: form,
    });
    if (!response.ok) throw new Error((await response.text()) || `上传失败 (${response.status})`);
    const stored = await response.json();
    state.fileNames.push(stored.name || file.name);
    if (stored.id) state.fileIds.push(stored.id);
    toast(`已添加文件 ${stored.name || file.name}`);
    if (state.view === 'chat') renderChat();
    if (state.view === 'files') await renderFiles();
  } catch (error) { toast(`文件上传失败：${error.message}`); }
  event.target.value = '';
}

async function renderFiles() {
  title('文件与产物');
  state.artifacts = await api('/api/artifacts');
  $('#view').innerHTML = `<div class="page"><h2>文件与产物</h2><p class="page-sub">已上传文件和 Agent 生成结果按当前工作区登记。</p>
    <div class="toolbar"><button class="btn primary" onclick="chooseFile()">＋ 上传文件</button><span class="tag">${state.artifacts.length} 个文件</span></div>
    <table class="table"><thead><tr><th>文件名</th><th>类型</th><th>大小</th><th>创建时间</th><th>操作</th></tr></thead><tbody>
      ${state.artifacts.length ? state.artifacts.map((artifact) => `<tr><td>▧ ${escapeHtml(artifact.name)}</td><td>${escapeHtml(artifact.kind)}</td><td>${escapeHtml(artifact.size)} B</td><td>${escapeHtml(artifact.created_at)}</td><td><button class="btn" onclick="download('${encodeURIComponent(artifact.id)}')">下载</button></td></tr>`).join('') : '<tr><td colspan="5">暂无文件</td></tr>'}
    </tbody></table></div>`;
}

async function download(id) {
  try {
    const response = await fetch(`/api/artifacts/${encodeURIComponent(decodeURIComponent(id))}/download`, { headers: { 'X-Demo-User': state.userId, 'X-Demo-Tenant': state.tenant } });
    if (!response.ok) throw new Error('下载失败，请刷新文件列表后重试');
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = response.headers.get('Content-Disposition')?.match(/filename="?([^";]+)"?/i)?.[1] || 'agent-result.md';
    anchor.click();
    URL.revokeObjectURL(url);
  } catch (error) { toast(error.message); }
}

async function renderAdmin() {
  title('运行控制台');
  const data = await api('/api/admin/overview');
  $('#view').innerHTML = `<div class="page"><h2>运行控制台</h2><p class="page-sub">查看当前工作区的会话、任务、文件和审计记录。</p>
    <div class="stat-row">${Object.entries(data.counts).map(([key, value]) => `<div class="stat"><small>${({ conversations: '会话', tasks: 'Agent 任务', artifacts: '产物', audit: '审计事件' })[key] || escapeHtml(key)}</small><b>${escapeHtml(value)}</b></div>`).join('')}</div>
    <div class="setting-grid"><div class="setting-card"><h3>服务状态</h3>${data.services.map((service) => `<div class="service"><b>${escapeHtml(service.name)}</b><span>● ${escapeHtml(service.status)}</span></div>`).join('')}</div>
      <div class="setting-card"><h3>工作区用量</h3><div class="service"><b>运行中任务</b><span>${escapeHtml(data.capacity.running)} / ${escapeHtml(data.capacity.limit)}</span></div><div class="service"><b>等待队列</b><span>${escapeHtml(data.capacity.queue)}</span></div><div class="service"><b>套餐</b><span>${escapeHtml(data.tenant.plan)}</span></div></div></div></div>`;
}

async function renderAudit() {
  title('审计与证据');
  const data = await api('/api/admin/overview');
  $('#view').innerHTML = `<div class="page"><h2>审计与证据</h2><p class="page-sub">查看当前租户最近的模型、检索、任务和文件操作记录。</p>
    <div class="audit-list">${data.audit.length ? data.audit.map((record) => `<div class="audit-row"><div><b>${escapeHtml(record.action)}</b><br><small>${escapeHtml(record.resource)}</small></div><small>${escapeHtml(record.created_at)}</small></div>`).join('') : '<div class="card">暂无审计记录</div>'}</div></div>`;
}

$('#refreshBtn').onclick = async () => {
  try {
    await load();
    toast('已从服务端刷新');
  } catch (error) { toast(error.message); }
};
$('#filePicker').addEventListener('change', uploadSelectedFile);
$$('.nav button').forEach((button) => button.addEventListener('click', () => nav(button.dataset.view)));
load().catch((error) => toast(`初始化失败：${error.message}`));
