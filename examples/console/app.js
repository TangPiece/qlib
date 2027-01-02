(() => {
  const $ = (id) => document.getElementById(id);

  let pollTimer = null;
  let currentJobId = null;
  let officialModels = [];
  // 任务运行中时禁止操作；非滚动模型还会额外禁用滚动专用准备控件。
  let jobBusy = false;
  // 切换滚动模型时强制用 status.configs 重建左侧下拉
  let lastRollingModelId = null;
  // 同一配置下用户改过 horizon 后，状态刷新不再覆盖
  let horizonTouched = false;
  let lastHorizonKey = "";
  // 一键更新包含的数据集，由 /api/data-coverage 下发
  let strategyOneClick = [];
  // 会改动数据日期范围的任务类型
  const DATA_JOB_KINDS = new Set(["strategy-data", "update-data", "l2-daily", "fund-cn"]);

  function toast(msg, isError = false) {
    const el = $("toast");
    el.hidden = false;
    el.textContent = msg;
    el.classList.toggle("error", !!isError);
    clearTimeout(toast._t);
    toast._t = setTimeout(() => {
      el.hidden = true;
    }, 4200);
  }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    let data = null;
    try {
      data = await res.json();
    } catch (_) {
      data = { error: `HTTP ${res.status}` };
    }
    if (!res.ok) {
      throw new Error((data && data.error) || `HTTP ${res.status}`);
    }
    return data;
  }

  function todayStamp() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}${m}${day}`;
  }

  function selectedModel() {
    const id = ($("modelSelect") && $("modelSelect").value) || "lightgbm_rolling";
    return (
      officialModels.find((m) => m.id === id) || {
        id: "lightgbm_rolling",
        kind: "rolling",
        exp_prefix: "LightGBM_Alpha158_rolling_7y1y",
        yamls: [],
        note: "",
      }
    );
  }

  function selectedYaml() {
    const model = selectedModel();
    const name = $("yamlSelect") && $("yamlSelect").value;
    return (model.yamls || []).find((y) => y.name === name) || (model.yamls || [])[0] || null;
  }

  function isRollingModel() {
    return selectedModel().kind === "rolling";
  }

  // 当前滚动模型各 config key 的实验名前缀，由 /api/status 下发
  let rollingExpPrefixes = {};

  // 最近一次 /api/status 给出的默认实验名（含资金、持仓和时分）
  let serverDefaultExpName = "";

  function defaultExpName() {
    if (serverDefaultExpName) return serverDefaultExpName;
    if (!isRollingModel()) {
      const model = selectedModel();
      const yaml = selectedYaml();
      const dataset = (yaml && yaml.dataset) || "default";
      return `${model.id}_${dataset}_${todayStamp()}`;
    }
    const key = ($("configSelect") && $("configSelect").value) || "";
    const prefix = (key && rollingExpPrefixes[key]) || selectedModel().exp_prefix || "rolling";
    return `${prefix}_${todayStamp()}`;
  }

  /** 去掉默认名末尾的日期时分，用来判断是不是同一份配置。 */
  function expNamePrefix(name) {
    return String(name || "").replace(/_\d{8}_\d{2}:\d{2}$/, "");
  }

  /**
   * 未手改时：训练框只在配置变化时换新时分，刷新不改已显示的名字；
   * 导出框优先填当前配置最近一次已经写入 MLflow 的实验。
   */
  function applyServerExpName(data) {
    const name = data && data.default_exp_name;
    if (!name) return;
    serverDefaultExpName = name;
    const expInput = $("expName");
    if (!expInput.dataset.touched) {
      const current = expInput.value.trim();
      if (!current || expNamePrefix(current) !== expNamePrefix(name)) {
        expInput.value = name;
      }
    }
    if (!$("exportExpName").dataset.touched) {
      $("exportExpName").value = data.latest_exp_name || expInput.value.trim() || name;
    }
  }

  /** 官方单次训练时禁用滚动 YAML / 写入结束日，更新数据仍可用。 */
  function applyPrepRollingState() {
    const rolling = isRollingModel();
    const prepHint = $("prepRollingHint");
    if (prepHint) prepHint.hidden = rolling;
    $("configSelect").disabled = !rolling || jobBusy;
    $("endDate").disabled = !rolling || jobBusy;
    $("btnSetEnd").disabled = !rolling || jobBusy;
  }

  /** 滚动训练保留 horizon；其他模型只展示官方 YAML，并提示不能改参数。 */
  function renderModelForm() {
    const model = selectedModel();
    const rolling = model.kind === "rolling";
    $("yamlField").hidden = rolling;
    $("modelHint").hidden = rolling;
    $("horizonField").hidden = !rolling;
    if (rolling) {
      $("btnTrain").textContent = `运行 ${model.label || "滚动"}`;
      if (model.default_horizon != null) {
        $("horizon").value = String(model.default_horizon);
      }
    } else {
      $("btnTrain").textContent = "运行 qrun";
    }
    const note = $("modelNote");
    // 滚动特殊模型（HIST/TCTS 等）与官方 qrun 共用 note 提示
    if (model.note) {
      note.hidden = false;
      note.textContent = model.note;
    } else {
      note.hidden = true;
      note.textContent = "";
    }
    if (!rolling) {
      const sel = $("yamlSelect");
      const prev = sel.value;
      sel.innerHTML = "";
      (model.yamls || []).forEach((y) => {
        const opt = document.createElement("option");
        opt.value = y.name;
        opt.textContent = y.label || y.name;
        sel.appendChild(opt);
      });
      if (prev && [...sel.options].some((opt) => opt.value === prev)) {
        sel.value = prev;
      }
    } else if (lastRollingModelId !== model.id) {
      // 换滚动模型：清空 configSelect 缓存标记，等 status 重建
      delete $("configSelect").dataset.ready;
      lastRollingModelId = model.id;
    }
    applyPrepRollingState();
    if (!$("expName").dataset.touched) {
      $("expName").value = defaultExpName();
      if (!$("exportExpName").dataset.touched) {
        $("exportExpName").value = $("expName").value;
      }
    }
  }

  async function loadModels() {
    const data = await api("/api/models");
    officialModels = data.models || [];
    const sel = $("modelSelect");
    sel.innerHTML = "";
    officialModels.forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.label || m.id;
      sel.appendChild(opt);
    });
    if ([...sel.options].some((opt) => opt.value === "lightgbm_rolling")) {
      sel.value = "lightgbm_rolling";
    }
    renderModelForm();
  }

  function setBusy(busy) {
    jobBusy = !!busy;
    $("btnUpdateData").disabled = jobBusy;
    $("btnL2Daily").disabled = jobBusy;
    $("btnFundCn").disabled = jobBusy;
    $("btnTrain").disabled = jobBusy;
    $("btnExport").disabled = jobBusy;
    syncStrategyButtons();
    // 滚动专用按钮还要受当前模型类型约束。
    applyPrepRollingState();
  }

  /** 策略数据更新按钮：任务运行中全部禁用；一键按钮在覆盖信息加载前也禁用。 */
  function syncStrategyButtons() {
    document.querySelectorAll("[data-strategy-update]").forEach((btn) => {
      btn.disabled = jobBusy || (btn.id === "btnStrategyDataAll" && !strategyOneClick.length);
    });
  }

  /** 读取并渲染各数据集的日期范围。 */
  async function refreshCoverage() {
    const body = $("strategyDataBody");
    try {
      const data = await api("/api/data-coverage");
      strategyOneClick = data.one_click || [];
      body.innerHTML = (data.datasets || [])
        .map((d) => {
          const range = d.error
            ? `<span class="sd-error">${escapeHtml(d.error)}</span>`
            : `${escapeHtml(d.start)} ~ ${escapeHtml(d.end)}`;
          const detail = `<a class="detail" href="/data_detail.html?dataset=${escapeAttr(d.id)}" target="_blank" rel="noopener">查看详情</a>`;
          const update = d.updatable
            ? `<button type="button" class="btn primary" data-strategy-update data-dataset="${escapeAttr(d.id)}" data-label="${escapeAttr(d.label)}">更新</button>`
            : "";
          return `<tr data-dataset-row="${escapeAttr(d.id)}">
            <td>${escapeHtml(d.label)}</td>
            <td class="sd-range">${range}</td>
            <td class="sd-note">${escapeHtml(d.note || "")}</td>
            <td class="sd-actions">${detail}${update}</td>
          </tr>`;
        })
        .join("");
      $("strategyDataHint").textContent =
        `一键更新依次执行 Qlib 行情、A 股、ETF、指数日线、指数成分和基本面因子。读取于 ${String(data.checked_at || "").replace("T", " ")}`;
    } catch (e) {
      body.innerHTML = `<tr><td colspan="4" class="sd-error">读取失败：${escapeHtml(e.message || e)}</td></tr>`;
    }
    syncStrategyButtons();
  }

  /** 启动策略数据更新任务。 */
  async function startStrategyUpdate(datasets, label) {
    if (jobBusy || !datasets.length) return;
    setBusy(true);
    try {
      const data = await api("/api/strategy-data", {
        method: "POST",
        body: JSON.stringify({ datasets }),
      });
      toast(`已启动更新：${label}`);
      await watchJob(data.job);
    } catch (e) {
      setBusy(false);
      toast(e.message, true);
    }
  }

  let marketWatchTimer = null;

  function setMarketWatchBusy(busy) {
    clearTimeout(marketWatchTimer);
    document.querySelectorAll("[data-market-watch]").forEach((b) => (b.disabled = busy));
    // 新标签页被提前关闭时收不到回执，超时后恢复按钮
    if (busy) marketWatchTimer = setTimeout(() => setMarketWatchBusy(false), 60000);
  }

  // 接收启动页回传的结果
  new BroadcastChannel("market-watch").addEventListener("message", (ev) => {
    const data = ev.data || {};
    setMarketWatchBusy(false);
    if (data.ok) {
      toast(data.started ? "市场观察已启动" : "已打开市场观察");
      return;
    }
    const errEl = $("marketWatchError");
    errEl.textContent = `市场观察打开失败：${data.error || "未知错误"}`;
    errEl.hidden = false;
    toast(errEl.textContent, true);
  });

  /** 点击时立即打开启动页，由它调用 /api/market-watch 并跳转，避免被浏览器拦截。 */
  function openMarketWatch() {
    $("marketWatchError").hidden = true;
    setMarketWatchBusy(true);
    window.open("/static/market_watch_launch.html", "_blank");
  }

  /** date input 的 YYYY-MM-DD → YYYYMMDD；空串保持为空 */
  function dateInputToYmd(value) {
    const s = String(value || "").trim();
    if (!s) return "";
    return s.replace(/-/g, "");
  }

  function fillConfigSelect(configs, preferredKey) {
    const sel = $("configSelect");
    const prev = preferredKey || sel.value;
    sel.innerHTML = "";
    Object.entries(configs || {}).forEach(([key, path]) => {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = `${key} — ${String(path).split("/").pop()}`;
      sel.appendChild(opt);
    });
    if (prev && [...sel.options].some((opt) => opt.value === prev)) {
      sel.value = prev;
    } else if (sel.options.length) {
      sel.selectedIndex = 0;
    }
    sel.dataset.ready = "1";
  }

  /** 切换工作流 YAML 时写入该文件的 horizon；同一配置下保留用户刚改的数字。 */
  function applyStatusHorizon(data) {
    const input = $("horizon");
    if (!input || !isRollingModel() || data.horizon == null) return;
    const key = `${data.model || ""}:${data.config_key || ""}`;
    if (key !== lastHorizonKey) {
      lastHorizonKey = key;
      horizonTouched = false;
    }
    if (!horizonTouched) {
      input.value = String(data.horizon);
    }
  }

  function renderStatus(data) {
    $("stToday").textContent = data.today || "—";
    const cal = data.calendar || {};
    if (cal.error) {
      $("stCalendar").textContent = `错误: ${cal.error}`;
    } else if (cal.first && cal.latest) {
      $("stCalendar").textContent = `${cal.first} .. ${cal.latest}`;
    } else {
      $("stCalendar").textContent = "—";
    }
    const ends = data.yaml_ends || {};
    $("stYamlEnds").textContent = [
      ends.data_handler_end || "?",
      ends.backtest_end || "?",
      ends.test_end || "?",
    ].join(" / ");

    if (data.active_job) {
      const j = data.active_job;
      $("stJob").textContent = `${j.kind} · ${j.status} · ${j.id}`;
      $("jobLog").textContent = j.log || "(等待日志…)";
      currentJobId = j.id;
      setBusy(true);
    } else if (!currentJobId) {
      $("stJob").textContent = "空闲";
      setBusy(false);
    }

    $("stMeta").textContent = `python: ${data.python || ""} · config: ${data.config_path || ""}`;

    if (data.exp_prefixes) rollingExpPrefixes = data.exp_prefixes;

    if (data.configs && isRollingModel()) {
      if (!$("configSelect").dataset.ready) {
        fillConfigSelect(data.configs, data.config_key);
      }
    }

    applyStatusHorizon(data);

    if (data.today && !$("endDate").value) {
      $("endDate").value = data.today;
    }
    if (!$("expName").value) {
      $("expName").value = defaultExpName();
    }
    if (!$("exportExpName").value) {
      $("exportExpName").value = $("expName").value;
    }
    applyServerExpName(data);
  }

  async function refreshStatus() {
    // 滚动读左侧 config；官方模型读右侧所选 YAML，状态条结束日随之变化。
    const params = new URLSearchParams();
    const model = selectedModel();
      if (model.kind === "qrun") {
        params.set("model", model.id);
        const yaml = ($("yamlSelect") && $("yamlSelect").value) || "";
        if (yaml) params.set("yaml", yaml);
      } else {
        const cfg = $("configSelect").value;
        if (cfg) params.set("config", cfg);
        params.set("model", model.id);
        // 只有用户改过 horizon 才覆盖 YAML，避免页面初始值 1 盖掉 yaml 里的 20
        if (horizonTouched) {
          const horizon = Number($("horizon").value);
          if (horizon >= 1) params.set("horizon", String(horizon));
        }
      }
    const data = await api(`/api/status?${params.toString()}`);
    // 滚动模型切换后 configs 可能变了，强制重建
    if (isRollingModel() && data.configs) {
      if (!$("configSelect").dataset.ready) {
        fillConfigSelect(data.configs, data.config_key);
      }
    }
    renderStatus(data);
    return data;
  }

  async function refreshResults() {
    const data = await api("/api/results");
    const body = $("resultsBody");
    const rows = data.results || [];
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="6">暂无 *_positions.json / 旧 HTML</td></tr>';
      return;
    }
    body.innerHTML = rows
      .map((r) => {
        const kind = r.strategy_label || (r.kind === "json" ? "训练模型" : "旧HTML");
        const fav = !!r.favorited;
        // 星标切换收藏；收藏项由服务端置顶
        return `<tr class="${fav ? "is-favorited" : ""}">
        <td class="col-fav">
          <button type="button" class="btn fav ${fav ? "on" : ""}"
            data-fav-result="${escapeAttr(r.filename)}"
            data-favorited="${fav ? "1" : "0"}"
            title="${fav ? "取消收藏" : "收藏"}"
            aria-label="${fav ? "取消收藏" : "收藏"}">${fav ? "★" : "☆"}</button>
        </td>
        <td>${escapeHtml(r.exp_name)}${r.profile_summary ? `<div class="hint">${escapeHtml(r.profile_summary)}</div>` : ""}</td>
        <td>${escapeHtml(kind)}</td>
        <td>${escapeHtml(r.mtime)}</td>
        <td>${r.size_mb} MB</td>
        <td class="actions">
          <a class="detail" href="${escapeAttr(r.url)}" target="_blank" rel="noopener">查看详情</a>
          <button type="button" class="btn danger" data-delete-result="${escapeAttr(r.filename)}" data-exp-name="${escapeAttr(r.exp_name)}">删除</button>
        </td>
      </tr>`;
      })
      .join("");
  }

  /** 首页独立卡片：读 /api/ep-forward，不混入训练历史。 */
  async function refreshEpForward() {
    const data = await api("/api/ep-forward");
    const gate = data.gate || {};
    $("epFwdVerdict").textContent = gate.verdict || (data.error ? "未导出" : "—");
    $("epFwdProgress").textContent = gate.progress || "—";
    $("epFwdLatest").textContent = data.latest_date || "—";
    const paper = gate.paper ? "YES" : "NO";
    const live = gate.live_ready ? "YES" : "NO";
    $("epFwdPaper").textContent = `${paper} / ${live}`;
    const bits = [];
    if (data.note) bits.push(data.note);
    if (data.n_days != null) bits.push(`${data.n_days} 个观察日`);
    if (data.generated_at) bits.push("导出 " + data.generated_at);
    if (data.error) bits.push(data.error);
    $("epFwdHint").textContent = bits.join(" · ") || "前向观察 / 非净值回测";
  }

  async function toggleFavorite(filename, favorited) {
    await api("/api/results/favorite", {
      method: "POST",
      body: JSON.stringify({ filename, favorited }),
    });
    toast(favorited ? "已收藏" : "已取消收藏");
    await refreshResults();
  }

  async function deleteResult(filename, expName) {
    // 连带删 MLflow 集成实验，以及列表里已经没有导出文件指向的 rolling_models。
    const ok = window.confirm(
      `删除「${expName}」？\n\n将删除该导出结果、对应的 MLflow 训练结果，以及历史列表不再引用的 rolling_models 训练数据。此操作不可恢复。`
    );
    if (!ok) return;
    const data = await api("/api/results/delete", {
      method: "POST",
      body: JSON.stringify({ filename }),
    });
    const n = (data.deleted || []).length;
    toast(`已删除 ${expName}（${n} 项）`);
    await refreshResults();
  }

  async function cleanupUnusedMlruns() {
    // 只保留历史列表引用的集成实验及其 rolling_models，其余 mlruns 实验永久删除；
    // 同时清理 .jobs 下已结束任务的日志文件。
    const ok = window.confirm(
      "清理未使用的 mlruns？\n\n将只保留历史列表中的实验及其引用的 rolling_models，其余训练结果会从磁盘永久删除；并清理已结束的任务日志。此操作不可恢复。"
    );
    if (!ok) return;
    const data = await api("/api/mlruns/cleanup", {
      method: "POST",
      body: JSON.stringify({}),
    });
    const n = (data.deleted || []).length;
    const kept = (data.kept || []).length;
    const m = (data.deleted_logs || []).length;
    let msg;
    if (!n && !m) {
      msg = "没有需要清理的实验或任务日志";
    } else if (m) {
      msg = `已清理 ${n} 项 mlruns，${m} 个任务日志；保留 ${kept} 个实验`;
    } else {
      msg = `已清理 ${n} 项 mlruns；保留 ${kept} 个实验`;
    }
    toast(msg);
    // 任务日志区写一行摘要，便于核对（不刷完整路径列表）
    $("jobLog").textContent = msg;
    await refreshResults();
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function escapeAttr(s) {
    return escapeHtml(s).replace(/'/g, "&#39;");
  }

  function stopPoll() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function startPoll(jobId) {
    currentJobId = jobId;
    setBusy(true);
    stopPoll();
    pollTimer = setInterval(async () => {
      try {
        const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
        $("stJob").textContent = `${job.kind} · ${job.status} · ${job.id}`;
        $("jobLog").textContent = job.log || "";
        const pre = $("jobLog");
        pre.scrollTop = pre.scrollHeight;
        if (job.status === "finished" || job.status === "failed") {
          stopPoll();
          setBusy(false);
          currentJobId = null;
          if (job.status === "finished") {
            toast(`${job.kind} 完成`);
            if (job.kind === "export") {
              refreshResults().catch(() => {});
            }
            if (job.kind === "ep-forward-refresh") {
              refreshEpForward().catch(() => {});
            }
          } else {
            toast(`${job.kind} 失败: ${job.error || "unknown"}`, true);
          }
          refreshStatus().catch(() => {});
          // 失败时前面的步骤也可能已写入，同样刷新日期范围
          if (DATA_JOB_KINDS.has(job.kind)) refreshCoverage();
        }
      } catch (err) {
        stopPoll();
        setBusy(false);
        toast(String(err.message || err), true);
      }
    }, 2000);
  }

  async function watchJob(job) {
    if (!job || !job.id) return;
    $("jobLog").textContent = job.log || "(启动中…)";
    startPoll(job.id);
  }

  $("btnRefresh").addEventListener("click", () => {
    refreshStatus()
      .then(() => Promise.all([refreshResults(), refreshEpForward(), refreshCoverage()]))
      .then(() => toast("已刷新"))
      .catch((e) => toast(e.message, true));
  });

  $("btnEpFwdRefresh").addEventListener("click", async () => {
    try {
      const data = await api("/api/ep-forward/refresh", {
        method: "POST",
        body: JSON.stringify({}),
      });
      toast("已启动 EP Forward 刷新");
      await watchJob(data.job);
    } catch (e) {
      toast(e.message, true);
    }
  });

  $("btnRefreshResults").addEventListener("click", () => {
    refreshResults()
      .then(() => toast("结果列表已刷新"))
      .catch((e) => toast(e.message, true));
  });

  /** 复制任务日志全文到剪贴板，便于粘贴排查。 */
  $("btnCopyLog").addEventListener("click", async () => {
    const text = ($("jobLog").textContent || "").trim();
    if (!text || text === "尚无任务") {
      toast("暂无日志可复制", true);
      return;
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText($("jobLog").textContent || "");
      } else {
        const ta = document.createElement("textarea");
        ta.value = $("jobLog").textContent || "";
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      toast("日志已复制");
    } catch (e) {
      toast(e.message || "复制失败", true);
    }
  });

  $("btnCleanupMlruns").addEventListener("click", () => {
    const btn = $("btnCleanupMlruns");
    btn.disabled = true;
    cleanupUnusedMlruns()
      .catch((e) => toast(e.message, true))
      .finally(() => {
        btn.disabled = false;
      });
  });

  $("resultsBody").addEventListener("click", (ev) => {
    const favBtn = ev.target.closest("[data-fav-result]");
    if (favBtn && !favBtn.disabled) {
      favBtn.disabled = true;
      const next = favBtn.dataset.favorited !== "1";
      toggleFavorite(favBtn.dataset.favResult, next)
        .catch((e) => toast(e.message, true))
        .finally(() => {
          favBtn.disabled = false;
        });
      return;
    }
    const btn = ev.target.closest("[data-delete-result]");
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    deleteResult(btn.dataset.deleteResult, btn.dataset.expName)
      .catch((e) => toast(e.message, true))
      .finally(() => {
        btn.disabled = false;
      });
  });

  $("horizon").addEventListener("input", () => {
    horizonTouched = true;
    // 改 horizon 后按新值重算实验名；未手改过的名字会被服务端结果替换
    clearTimeout($("horizon")._nameTimer);
    $("horizon")._nameTimer = setTimeout(() => {
      refreshStatus().catch((e) => toast(e.message, true));
    }, 250);
  });

  $("configSelect").addEventListener("change", () => {
    // 换 YAML 后 horizon 回到文件里的值，不再沿用上一个配置手改的数字
    horizonTouched = false;
    refreshStatus().catch((e) => toast(e.message, true));
  });

  $("modelSelect").addEventListener("change", () => {
    // 切换模型时重置未手动改过的实验名，并重建滚动配置下拉
    delete $("expName").dataset.touched;
    delete $("exportExpName").dataset.touched;
    horizonTouched = false;
    serverDefaultExpName = "";
    renderModelForm();
    refreshStatus().catch((e) => toast(e.message, true));
  });

  $("yamlSelect").addEventListener("change", () => {
    refreshStatus().catch((e) => toast(e.message, true));
  });

  $("expName").addEventListener("input", () => {
    $("expName").dataset.touched = "1";
  });

  $("expName").addEventListener("change", () => {
    if (!$("exportExpName").dataset.touched) {
      $("exportExpName").value = $("expName").value;
    }
  });
  $("exportExpName").addEventListener("input", () => {
    $("exportExpName").dataset.touched = "1";
  });

  $("btnSetEnd").addEventListener("click", async () => {
    try {
      const date = $("endDate").value;
      const model = selectedModel();
      const config = $("configSelect").value;
      const data = await api("/api/set-end-date", {
        method: "POST",
        body: JSON.stringify({ date, config, model: model.id }),
      });
      toast(`结束日已写入 ${data.date}`);
      await refreshStatus();
    } catch (e) {
      toast(e.message, true);
    }
  });

  $("btnUpdateData").addEventListener("click", async () => {
    try {
      const model = selectedModel();
      const payload = {
        skip_download: $("skipDownload").checked,
        force: $("forceDownload").checked,
        model: model.id,
      };
      // 滚动模型：同步当前选中的 YAML 结束日
      if (isRollingModel() && $("configSelect").value) {
        payload.configs = [$("configSelect").value];
      }
      const data = await api("/api/update-data", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast("已启动数据更新");
      await watchJob(data.job);
    } catch (e) {
      toast(e.message, true);
    }
  });

  // Level2 因子计算：起止日都空 → all；有区间则传 --start/--end
  $("btnL2Daily").addEventListener("click", async () => {
    try {
      const start = dateInputToYmd($("l2StartDate").value);
      const end = dateInputToYmd($("l2EndDate").value);
      if ((start && !end) || (!start && end)) {
        toast("起始日与结束日需同时填写，或都留空跑 all", true);
        return;
      }
      const payload = {
        force: $("l2Force").checked,
        start,
        end,
      };
      const data = await api("/api/l2-daily", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast(start ? `已启动 l2_daily ${start}~${end}` : "已启动 l2_daily all");
      await watchJob(data.job);
    } catch (e) {
      toast(e.message, true);
    }
  });

  // 财务：fund_cn compute/all，可选 dump
  $("btnFundCn").addEventListener("click", async () => {
    try {
      const trade_start = ($("fundTradeStart").value || "").trim();
      const trade_end = ($("fundTradeEnd").value || "").trim();
      if (!trade_start || !trade_end) {
        toast("财务更新需填写交易日起止日", true);
        return;
      }
      const full_all = $("fundFullAll").checked;
      const no_r2 = $("fundNoR2").checked;
      const dump = $("fundDump").checked;
      const payload = { trade_start, trade_end, full_all, no_r2, dump };
      const data = await api("/api/fund-cn", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const mode = full_all ? "all" : "compute";
      toast(`已启动 fund_cn ${mode}${dump ? " + dump" : ""}`);
      await watchJob(data.job);
    } catch (e) {
      toast(e.message, true);
    }
  });

  $("btnStrategyDataAll").addEventListener("click", () => {
    startStrategyUpdate(strategyOneClick, "一键更新行情");
  });

  $("strategyDataBody").addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-dataset]");
    if (btn && !btn.disabled) startStrategyUpdate([btn.dataset.dataset], btn.dataset.label);
  });

  document.querySelectorAll("[data-market-watch]").forEach((btn) => {
    btn.addEventListener("click", openMarketWatch);
  });

  $("btnTrain").addEventListener("click", async () => {
    try {
      const exp_name = $("expName").value.trim() || defaultExpName();
      $("expName").value = exp_name;
      if (!$("exportExpName").dataset.touched) {
        $("exportExpName").value = exp_name;
      }
      const model = selectedModel();
      const payload = { model: model.id, exp_name };
      if (model.kind === "qrun") {
        const yaml = $("yamlSelect").value;
        if (!yaml) {
          toast("请选择官方 YAML", true);
          return;
        }
        payload.yaml = yaml;
      } else {
        payload.config = $("configSelect").value;
        payload.horizon = Number($("horizon").value || model.default_horizon || 1);
      }
      const data = await api("/api/train", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast(`已启动训练 ${data.exp_name}`);
      await watchJob(data.job);
    } catch (e) {
      toast(e.message, true);
    }
  });

  $("btnExport").addEventListener("click", async () => {
    try {
      const exp_name = $("exportExpName").value.trim();
      if (!exp_name) {
        toast("请填写 exp_name", true);
        return;
      }
      const data = await api("/api/export", {
        method: "POST",
        body: JSON.stringify({ exp_name }),
      });
      toast(`已启动导出 ${data.exp_name}`);
      await watchJob(data.job);
    } catch (e) {
      toast(e.message, true);
    }
  });

  refreshCoverage();

  loadModels()
    .then(() => refreshStatus())
    .then((data) => {
      if (data.active_job && data.active_job.id) {
        watchJob(data.active_job);
      }
      return Promise.all([refreshResults(), refreshEpForward()]);
    })
    .catch((e) => toast(e.message, true));
})();
