import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 3000);

function readProjectStats() {
  const formPath = path.join(
    __dirname,
    "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form",
  );
  const cfgPath = path.join(__dirname, "edt/benchmark/src/Configuration/Configuration.mdo");
  const formExists = fs.existsSync(formPath);
  const cfgText = fs.existsSync(cfgPath) ? fs.readFileSync(cfgPath, "utf8") : "";
  const commonModules = (cfgText.match(/<commonModules>/g) || []).length;
  return { formExists, commonModules };
}

function renderHtml(stats) {
  return `<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>1C Bottleneck Benchmark — Предпросмотр интерфейса</title>
  <style>
    :root {
      --bg: #f6f7f9;
      --surface: #ffffff;
      --border: #e5e7eb;
      --text: #111827;
      --muted: #6b7280;
      --ok: #166534;
      --err: #b91c1c;
      --warn: #b45309;
      --accent: #1d4ed8;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    .wrap { max-width: 1120px; margin: 0 auto; padding: 20px; }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px 18px;
      margin-bottom: 14px;
    }
    .top-bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }
    .controls { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    select, button {
      font: inherit;
      font-size: 14px;
      padding: 7px 11px;
      border-radius: 7px;
      border: 1px solid #d1d5db;
      background: #fff;
      color: var(--text);
    }
    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #fff;
      font-weight: 600;
      cursor: pointer;
    }
    button.secondary { cursor: pointer; }
    button:disabled { opacity: 0.45; cursor: not-allowed; }
    .hint { font-size: 13px; color: var(--muted); margin-top: 8px; }
    .hint.warn { color: var(--warn); font-weight: 500; }
    .progress-box {
      display: none;
      background: #f8fafc;
      border: 1px solid #cbd5e1;
      border-radius: 10px;
      padding: 14px 16px;
      margin-bottom: 14px;
    }
    .progress-box.active { display: block; }
    .progress-head { font-weight: 600; font-size: 14px; margin-bottom: 8px; }
    .bar-track { height: 10px; background: #e2e8f0; border-radius: 999px; overflow: hidden; margin-bottom: 8px; }
    .bar-fill { height: 100%; width: 0%; background: var(--accent); transition: width 0.25s ease; }
    .progress-curr { font-size: 13.5px; color: var(--accent); margin-bottom: 4px; }
    .progress-done { font-size: 12.5px; color: var(--muted); }
    .tree-toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; margin-bottom: 8px; }
    .summary { font-size: 13px; color: var(--muted); margin-bottom: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
    th { font-size: 12px; text-transform: uppercase; letter-spacing: 0.03em; color: var(--muted); background: #fafafa; }
    td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
    tr.row { cursor: pointer; }
    tr.row:hover { background: #f9fafb; }
    tr.row.selected { background: #eff6ff; }
    tr.group td:first-child { font-weight: 600; }
    tr.child td:first-child { padding-left: 28px; }
    .st-ok { color: var(--ok); font-weight: 500; }
    .st-err { color: var(--err); font-weight: 500; }
    .st-warn { color: var(--warn); font-weight: 500; }
    .st-run { color: var(--accent); font-weight: 500; }
    .st-muted { color: var(--muted); }
    .meta { font-size: 12px; color: var(--muted); display: flex; gap: 16px; flex-wrap: wrap; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <div class="top-bar">
        <div>
          <strong>Пульт диагностики производительности 1С</strong>
          <div class="meta">
            <span>Конфигурация EDT: ${stats.formExists ? "Form.form синхронизирована" : "не найдена"}</span>
            <span>Общих модулей: ${stats.commonModules}</span>
          </div>
        </div>
        <div class="controls">
          <label style="font-size:13px;color:var(--muted)">База:
            <select id="ibMode">
              <option value="file">Файловая ИБ</option>
              <option value="cs">Клиент-серверная ИБ</option>
            </select>
          </label>
          <select id="profileSelect"></select>
          <button class="primary" id="runBtn">▶ Запустить диагностику</button>
        </div>
      </div>
      <div id="preflightHint" class="hint"></div>
    </div>

    <div id="progressBox" class="progress-box">
      <div id="progressHead" class="progress-head"></div>
      <div class="bar-track"><div id="barFill" class="bar-fill"></div></div>
      <div id="progressCurr" class="progress-curr"></div>
      <div id="progressDone" class="progress-done"></div>
    </div>

    <div class="card">
      <div class="tree-toolbar">
        <strong>Дерево тестов (вкладка «Диагноз»)</strong>
        <button class="secondary" id="runNodeBtn" disabled>▶ Запустить выбранный тест</button>
      </div>
      <div id="treeSummary" class="summary"></div>
      <table>
        <thead>
          <tr>
            <th>Тест / группа</th>
            <th>Статус</th>
            <th class="num">Измерение</th>
          </tr>
        </thead>
        <tbody id="treeBody"></tbody>
      </table>
    </div>
  </div>

  <script>
    const spinner = ["◐", "◓", "◑", "◒"];
    const testsPlan = [
      { id: "cpu", group: true, name: "Процессор и код 1С" },
      { id: "BSL_ADAPTIVE_SPEED", parent: "cpu", name: "Скорость кода 1С", desc: "измеряет скорость выполнения алгоритмов на языке 1С", status: "✓ Пройден", cls: "st-ok", val: "118 нс/итер" },
      { id: "CPU_FIXED_PACKAGE", parent: "cpu", name: "Базовый расчёт процессора", desc: "считает эталонный пакет вычислений на одном ядре CPU", status: "✓ Пройден", cls: "st-ok", val: "242 мс" },
      { id: "CPU_NATIVE_FREQ", parent: "cpu", name: "Частота CPU (нативная компонента)", desc: "измеряет реальную частоту ядра", status: "● Можно запустить", cls: "st-run", val: "—" },
      { id: "db", group: true, name: "База данных и транзакции" },
      { id: "DB_POINT_QUERY", parent: "db", name: "Точечный запрос к базе", desc: "измеряет задержку чтения одной записи по индексу", status: "✓ Пройден", cls: "st-ok", val: "8.4 мс" },
      { id: "TX_SPLIT_COMMIT", parent: "db", name: "Запись по одной транзакции", desc: "проверяет накладные расходы коротких транзакций", status: "▲ Медленнее нормы", cls: "st-err", val: "412 мс" },
      { id: "TX_LOCK_KEY", parent: "db", name: "Конкуренция управляемых блокировок", desc: "проверяет ожидания на ключах блокировок", status: "⊘ Только К/С", cls: "st-muted", val: "—", csOnly: true },
      { id: "disk", group: true, name: "Диск и память" },
      { id: "MEM_COLLECTION", parent: "disk", name: "Память и таблицы значений", desc: "проверяет работу с коллекциями в ОЗУ", status: "○ Не запускался", cls: "st-muted", val: "—" },
      { id: "FILE_STORAGE_SERIES", parent: "disk", name: "Чтение и запись файлов на диск", desc: "серия последовательных и случайных обращений к диску", status: "● Можно запустить", cls: "st-run", val: "—" },
    ];

    let selectedId = "TX_SPLIT_COMMIT";
    let timer = null;

    const ibMode = document.getElementById("ibMode");
    const profileSelect = document.getElementById("profileSelect");
    const preflightHint = document.getElementById("preflightHint");
    const runBtn = document.getElementById("runBtn");
    const runNodeBtn = document.getElementById("runNodeBtn");
    const treeBody = document.getElementById("treeBody");
    const treeSummary = document.getElementById("treeSummary");
    const progressBox = document.getElementById("progressBox");
    const progressHead = document.getElementById("progressHead");
    const barFill = document.getElementById("barFill");
    const progressCurr = document.getElementById("progressCurr");
    const progressDone = document.getElementById("progressDone");

    function fillProfiles() {
      const isFile = ibMode.value === "file";
      const prev = profileSelect.value || "guest-fast-single";
      profileSelect.innerHTML = "";
      const items = [
        ["guest-fast-single", "Быстрая проверка (7 базовых тестов, ~15 с)"],
        ["guest-full-single", "Полная проверка (базовые + доп. тесты, ~1 мин)"],
        ["guest-posting", isFile ? "Проведение документов (только К/С — недоступно в файловой)" : "Проведение документов (2 сеанса, К/С, ~3 мин)"],
        ["guest-mixed", isFile ? "Нагрузочный тест (1→2→4 сеанса, К/С)" : "Нагрузочный тест (1→2→4 сеанса, К/С)"],
      ];
      if (isFile) items[3][1] = "Нагрузочный тест (только К/С — недоступно в файловой)";
      for (const [val, label] of items) {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = label;
        profileSelect.appendChild(opt);
      }
      profileSelect.value = prev;
      onProfileChange();
      renderTree();
    }

    function onProfileChange() {
      const isFile = ibMode.value === "file";
      const code = profileSelect.value;
      if (isFile && (code === "guest-posting" || code === "guest-mixed")) {
        profileSelect.value = "guest-fast-single";
        preflightHint.className = "hint warn";
        preflightHint.textContent = "⚠ Профиль недоступен в текущей базе: требует клиент-серверную ИБ. Возвращена «Быстрая проверка».";
      } else {
        preflightHint.className = "hint";
        preflightHint.textContent = "Выбранный режим готов к запуску. Все 4 профиля остаются видимыми в списке с явными пометками.";
      }
    }

    function getLeafChildren(groupId) {
      return testsPlan.filter((t) => !t.group && t.parent === groupId);
    }

    function isRunnable(item) {
      if (item.csOnly && ibMode.value === "file") return false;
      return true;
    }

    function renderTree() {
      const leaves = testsPlan.filter((t) => !t.group);
      let ok = 0, dev = 0, notRun = 0, unavail = 0;
      for (const t of leaves) {
        const st = t.csOnly && ibMode.value === "file" ? "⊘ Только К/С" : t.status;
        if (st.startsWith("✓")) ok++;
        else if (st.startsWith("▲")) dev++;
        else if (st.startsWith("⊘")) unavail++;
        else notRun++;
      }
      treeSummary.textContent =
        \`✓ Пройдено: \${ok} · ▲ Отклонений: \${dev} · ○ Не запускались: \${notRun} · ⊘ Недоступно: \${unavail} · Выберите тест или группу и нажмите «▶ Запустить выбранный тест»\`;

      treeBody.innerHTML = "";
      for (const item of testsPlan) {
        const tr = document.createElement("tr");
        tr.className = "row " + (item.group ? "group" : "child") + (item.id === selectedId ? " selected" : "");
        let statusText = item.status || "";
        let cls = item.cls || "st-muted";
        let valText = item.group ? "" : item.val;

        if (item.group) {
          const kids = getLeafChildren(item.id);
          const gOk = kids.filter((k) => k.status.startsWith("✓")).length;
          const gDev = kids.filter((k) => k.status.startsWith("▲")).length;
          const done = gOk + gDev;
          if (gDev > 0) { statusText = \`▲ \${gDev} откл. · \${done} из \${kids.length}\`; cls = "st-err"; }
          else if (gOk === kids.length) { statusText = \`✓ \${gOk} из \${kids.length} пройдено\`; cls = "st-ok"; }
          else if (done > 0) { statusText = \`● \${done} из \${kids.length} пройдено\`; cls = "st-run"; }
          else { statusText = \`○ Не запускалось (\${kids.length})\`; cls = "st-muted"; }
        } else if (item.csOnly && ibMode.value === "file") {
          statusText = "⊘ Только К/С";
          cls = "st-muted";
          valText = "—";
        }

        tr.innerHTML = \`<td>\${item.name}</td><td class="\${cls}">\${statusText}</td><td class="num">\${valText}</td>\`;
        tr.onclick = () => { selectedId = item.id; renderTree(); };
        treeBody.appendChild(tr);
      }

      const sel = testsPlan.find((t) => t.id === selectedId);
      if (!sel) {
        runNodeBtn.disabled = true;
        runNodeBtn.textContent = "▶ Запустить выбранный тест";
      } else if (sel.group) {
        const runnableKids = getLeafChildren(sel.id).filter(isRunnable);
        runNodeBtn.disabled = runnableKids.length === 0 || !!timer;
        runNodeBtn.textContent = runnableKids.length ? \`▶ Запустить группу (\${runnableKids.length} тест.)\` : "⊘ Нет доступных тестов";
      } else if (!isRunnable(sel)) {
        runNodeBtn.disabled = true;
        runNodeBtn.textContent = "⊘ Только клиент-сервер";
      } else {
        runNodeBtn.disabled = !!timer;
        runNodeBtn.textContent = "▶ Запустить этот тест";
      }
    }

    function runSequence(targets) {
      if (timer || !targets.length) return;
      let idx = 0;
      let tick = 0;
      const doneList = [];
      progressBox.classList.add("active");
      runBtn.disabled = true;
      runNodeBtn.disabled = true;

      function step() {
        const curr = targets[idx];
        const pct = Math.min(100, Math.max(8, Math.round((idx / targets.length) * 100)));
        const rem = targets.length - idx;
        progressHead.textContent = \`\${spinner[tick % 4]} Тест \${idx + 1} из \${targets.length} (\${pct}%) · выполнено: \${idx} · осталось: \${rem} · прошло \${tick} с\`;
        barFill.style.width = pct + "%";
        progressCurr.textContent = \`Сейчас тестируется: \${curr.name} — \${curr.desc}\`;
        progressDone.textContent = doneList.length ? "Уже готово: " + doneList.slice(-3).join(" · ") : "";
        tick++;
        if (tick % 2 === 0) {
          const ms = (Math.random() * 180 + 12).toFixed(1) + " мс";
          curr.status = "✓ Пройден";
          curr.cls = "st-ok";
          curr.val = ms;
          doneList.push(\`✓ \${curr.name} (\${ms})\`);
          idx++;
          renderTree();
          if (idx >= targets.length) {
            clearInterval(timer);
            timer = null;
            barFill.style.width = "100%";
            progressBox.classList.remove("active");
            runBtn.disabled = false;
            renderTree();
          }
        }
      }
      step();
      timer = setInterval(step, 450);
    }

    ibMode.onchange = fillProfiles;
    profileSelect.onchange = onProfileChange;
    runBtn.onclick = () => runSequence(testsPlan.filter((t) => !t.group && isRunnable(t)));
    runNodeBtn.onclick = () => {
      const sel = testsPlan.find((t) => t.id === selectedId);
      if (!sel) return;
      const targets = sel.group ? getLeafChildren(sel.id).filter(isRunnable) : (isRunnable(sel) ? [sel] : []);
      runSequence(targets);
    };

    fillProfiles();
  </script>
</body>
</html>`;
}

const server = http.createServer((req, res) => {
  if (req.url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ ok: true }));
    return;
  }
  const stats = readProjectStats();
  res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  res.end(renderHtml(stats));
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`Preview server listening on http://0.0.0.0:${PORT}`);
});
