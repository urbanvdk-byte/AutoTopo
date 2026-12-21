/* Optional, read-only Yandex Maps 2.1 background. No Yandex imagery is exported. */
(() => {
  const KEY = "AutoTopo.yandex.browserKey";
  const ALPHA = "AutoTopo.yandex.overlayOpacity";
  const host = el("satellite-map");
  let base = "none", map = null, sdkPromise = null, sdkKey = null;
  let opacity = .85, key = "", rendered = null, projected = null, projectedId = null;
  let records = [], revision = 0, refreshTimer = 0;
  let activeRequest = 0;
  try {
    key = localStorage.getItem(KEY) || "";
    const saved = localStorage.getItem(ALPHA);
    if (saved !== null && Number.isFinite(+saved)) opacity = Math.max(0, Math.min(1, +saved));
  } catch {}
  const active = () => base !== "none";
  const label = () => ({none:"Подложка", satellite:"Спутник", hybrid:"Гибрид"})[base];
  function updateButton() {
    el("basemap").querySelector("span").textContent = label();
    el("basemap").classList.toggle("active", active());
    el("basemap").setAttribute("aria-pressed", String(active()));
  }
  function saveSettings() {
    try {
      if (key) localStorage.setItem(KEY, key);
      else localStorage.removeItem(KEY);
      localStorage.setItem(ALPHA, String(opacity));
    } catch {}
  }
  function close() {
    activeRequest++;
    revision++;
    clearTimeout(refreshTimer);
    base = "none";
    host.hidden = true;
    el("map").classList.remove("satellite-mode");
    updateButton();
    draw();
  }
  function loadSdk() {
    if (sdkPromise && sdkKey === key) return sdkPromise;
    if (sdkKey && sdkKey !== key) return Promise.reject(Error("Ключ изменён. Обновите страницу для его применения."));
    sdkKey = key;
    sdkPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      let done = false;
      const expire = setTimeout(() => fail("Яндекс Карты не загрузились. Проверьте сеть и HTTP Referer ключа."), 25000);
      function fail(text) {
        if (done) return;
        done = true;
        clearTimeout(expire);
        script.remove();
        reject(Error(text));
      }
      script.async = true;
      script.src = "https://api-maps.yandex.ru/2.1/?lang=ru_RU&apikey=" + encodeURIComponent(key);
      script.onerror = () => fail("Не удалось загрузить API Яндекс Карт.");
      script.onload = () => {
        if (done) return;
        if (!window.ymaps) return fail("API не инициализировался. Проверьте ключ.");
        try {
          window.ymaps.ready(() => {
            if (done) return;
            done = true;
            clearTimeout(expire);
            resolve(window.ymaps);
          }, () => fail("Яндекс отклонил API-ключ или не удалось инициализировать карту."));
        } catch { fail("Не удалось запустить API Яндекс Карт."); }
      };
      document.head.appendChild(script);
    }).catch(err => {
      sdkPromise = null;
      sdkKey = null;
      throw err;
    });
    return sdkPromise;
  }
  // Existing plan paths use metres relative to the project centre. The Python
  // worker already implements the exact inverse UTM -> WGS84 transformation.
  async function projectPaths(snapshot, planId) {
    const points = [], lengths = [];
    for (const a of snapshot.paths) {
      lengths.push(a[2].map(ring => {
        for (const p of ring) points.push(p);
        return ring.length;
      }));
    }
    const result = await api("coordinates/" + planId, points);
    if (result.length !== points.length) throw Error("Не удалось преобразовать координаты плана.");
    let i = 0;
    return lengths.map(rings => rings.map(count => Array.from({length: count}, () => {
      const [lon,lat] = result[i++];
      return [lat,lon]; // Yandex JS API 2.1 is latitude, longitude.
    })));
  }
  function areaBounds(snapshot, coords) {
    const i = snapshot.paths.findIndex(a => a[0] === "PROJECT_BOUNDARY");
    const ring = i < 0 ? [] : coords[i].flat();
    if (ring.length) return [[Math.min(...ring.map(p=>p[0])),Math.min(...ring.map(p=>p[1]))],
      [Math.max(...ring.map(p=>p[0])),Math.max(...ring.map(p=>p[1]))]];
    const [w,s,e,n] = snapshot.report.bounds;
    return [[s,w],[n,e]];
  }
  function fitSatellite() {
    if (!map || !projected || projectedId !== id || rendered !== data) return;
    Promise.resolve(map.setBounds(areaBounds(data, projected), {
      checkZoomRange:true, zoomMargin:[65,60,45,60]
    })).catch(() => toast("Не удалось вписать область на спутниковой карте."));
  }
  function stroke(col, layer) {
    if (layer === "PROJECT_BOUNDARY") return "#37e6d5";
    if (/^(BUILDINGS|BUILDING_ROOFS|BUILDINGS_MINOR)$/.test(layer)) return "#fff2ac";
    if (/^(GREEN_AREAS|TREES|TREE_ROWS|CROWNS|LAWNS|SHRUBS)$/.test(layer)) return "#98f2a0";
    if (/^(CADASTRE|DIMENSIONS|VERTICES)/.test(layer)) return "#ffb36b";
    if (/^(WATER|UTILITIES|RELIEF)/.test(layer)) return "#91d9ff";
    if (/^(SLOPES|RETAINING_WALLS)/.test(layer)) return "#ffd099";
    return "#ffffff";
  }
  function updateVisibility() {
    if (!map) return;
    const zoom = map.getZoom();
    for (const {obj,path,isLabel} of records) {
      const show = opacity > 0 && (path[0] === "GRID" || data.index[path[1]]) && visible(path) && (!isLabel || zoom >= 17 || data.index[path[1]]?.target);
      obj.options.set("visible", !!show);
      if (!isLabel) {
        obj.options.set("strokeOpacity", opacity);
        if (path[4]) obj.options.set("fillOpacity", opacity * .23);
        else if (path[2][0]?.length === 1) obj.options.set("fillOpacity", opacity);
      }
    }
    host.style.setProperty("--overlay-opacity", opacity);
  }
  function makeObjects(sdk, snapshot, coords) {
    const result = [];
    const LabelLayout = sdk.templateLayoutFactory.createClass(
      '<span class="satellite-label">$[properties.label]</span>'
    );
    snapshot.paths.forEach((a,i) => {
      const [layer, fid, , col, fill, width, dash, name] = a;
      const rings = coords[i].filter(r=>r.length);
      if (!rings.length) return;
      const common = {interactivityModel:"default#transparent", hasBalloon:false, hasHint:false};
      const lineOptions = {...common, strokeColor:stroke(col,layer), strokeOpacity:opacity,
        strokeWidth:layer==="PROJECT_BOUNDARY"?3:Math.max(1,Math.min(3,Number(width)*2.5||1)),
        strokeStyle:dash||layer==="PROJECT_BOUNDARY"?"dash":"solid"};
      if (name) {
        const obj = new sdk.Placemark(rings[0][0], {label:esc(name)}, {...common,
          iconLayout:LabelLayout, iconOffset:[0,0], zIndex:500});
        result.push({obj,path:a,isLabel:true});
      } else if (fill && rings[0].length>=4) {
        const obj = new sdk.Polygon(rings, {}, {...lineOptions,
          fillColor:"#"+fill, fillOpacity:opacity*.23, zIndex:layer==="PROJECT_BOUNDARY"?450:100});
        result.push({obj,path:a,isLabel:false});
      } else {
        for (const r of rings) {
          const obj = r.length===1
            ? new sdk.Circle([r[0],.4],{}, {...lineOptions,fillColor:stroke(col,layer),fillOpacity:opacity})
            : new sdk.Polyline(r,{}, {...lineOptions,zIndex:layer==="PROJECT_BOUNDARY"?450:200});
          result.push({obj,path:a,isLabel:false});
        }
      }
    });
    return result;
  }
  async function sync() {
    if (!active() || !map || !data) return;
    if (rendered === data && projectedId === id) { updateVisibility(); return; }
    const snapshot = data, planId=id, current = ++revision;
    const recenter = projectedId !== planId || !projected;
    try {
      const coords = await projectPaths(snapshot,planId);
      if (!active() || current !== revision || data !== snapshot || id !== planId) return;
      const next = makeObjects(window.ymaps,snapshot,coords);
      map.geoObjects.removeAll();
      records = next;
      for (const {obj} of records) map.geoObjects.add(obj);
      projected = coords;
      projectedId = planId;
      rendered = snapshot;
      updateVisibility();
      if (recenter) fitSatellite();
    } catch {
      if (current === revision && active()) {
        close();
        toast("Не удалось наложить чертёж на карту. Вернулись к топоплану.");
      }
    }
  }
  function planChanged() {
    if (!active() || !map) return;
    if (rendered === data && projectedId === id) { updateVisibility(); return; }
    clearTimeout(refreshTimer);
    // Immediately discard old overlay once a different plan has been opened.
    if (projectedId && projectedId !== id) {
      map.geoObjects.removeAll();
      records = [];
      rendered = null;
    }
    refreshTimer = setTimeout(sync,80);
  }
  async function open(kind) {
    if (!data || !id) return toast("Сначала сформируйте план.");
    if (!key) { menu(); return toast("Введите ключ JavaScript API Яндекс Карт."); }
    if (map && sdkKey !== key) return toast("Обновите страницу, чтобы применить новый ключ.");
    const request = ++activeRequest;
    const type = kind === "hybrid" ? "yandex#hybrid" : "yandex#satellite";
    try {
      toast("Загрузка спутниковой карты…");
      const sdk = await loadSdk();
      if (request !== activeRequest) return;
      setTool("");
      host.hidden = false;
      el("map").classList.add("satellite-mode");
      base = kind;
      updateButton();
      if (!map) {
        const [w,s,e,n] = data.report.bounds;
        map = new sdk.Map(host,{center:[(s+n)/2,(w+e)/2],zoom:17,type,controls:[]},
          {autoFitToViewport:"always",suppressMapOpenBlock:false});
        map.events.add("boundschange",updateVisibility);
        map.events.add("error",()=>toast("Ошибка спутниковой карты. Проверьте ключ и подключение."));
      } else {
        await Promise.resolve(map.setType(type));
        map.container.fitToViewport();
      }
      if (request !== activeRequest || !active()) return;
      await sync();
    } catch(err) {
      if (request !== activeRequest) return;
      close();
      toast(err?.message || "Не удалось открыть спутниковую карту.");
    }
  }
  function menu() {
    modal("Подложка карты",
      '<button class="item" id="baseNone">'+icon("map")+'<span class="grow">Без подложки</span>'+(base==="none"?icon("check"):"")+'</button>'+
      '<button class="item" id="baseSat">'+icon("satellite")+'<span class="grow">Яндекс · спутник</span>'+(base==="satellite"?icon("check"):"")+'</button>'+
      '<button class="item" id="baseHybrid">'+icon("layers")+'<span class="grow">Яндекс · гибрид</span>'+(base==="hybrid"?icon("check"):"")+'</button>'+
      '<label for="baseOpacity">Непрозрачность чертежа · <span id="baseOpacityValue">'+Math.round(opacity*100)+'%</span></label>'+
      '<input type="range" id="baseOpacity" min="0" max="100" step="5" value="'+Math.round(opacity*100)+'" style="padding:0;height:24px">'+
      '<label for="baseKey">Ключ JavaScript API</label>'+
      '<input id="baseKey" type="password" spellcheck="false" autocomplete="off" placeholder="'+(key?"Ключ сохранён в этом браузере":"Вставьте ключ Яндекс Карт")+'">'+
      '<button id="baseSave" class="primary">Сохранить ключ</button>'+
      (key?'<button id="baseRemove" class="item">Удалить сохранённый ключ</button>':'')+
      '<small>Снимки только для просмотра, не входят в экспорт. <a href="https://yandex.ru/legal/maps_api/" target="_blank" rel="noopener noreferrer">Условия Яндекс Карт</a>. Для правок вернитесь к топоплану.</small>');
    on("baseNone",()=>{dlg.close();close()});
    const choose = kind => {
      if (!key) { el("baseKey").focus(); return toast("Сначала сохраните ключ JavaScript API."); }
      dlg.close();open(kind);
    };
    on("baseSat",()=>choose("satellite"));
    on("baseHybrid",()=>choose("hybrid"));
    el("baseOpacity").oninput = e => {
      opacity = Number(e.target.value)/100;
      el("baseOpacityValue").textContent = e.target.value+"%";
      saveSettings();
      updateVisibility();
    };
    on("baseSave",()=>{
      const val=el("baseKey").value.trim();
      if (!val || !/^[A-Za-z0-9_-]{10,150}$/.test(val)) return toast("Проверьте значение ключа.");
      const changed = key !== val;
      key = val;
      saveSettings();
      el("baseKey").value = "";
      el("baseKey").placeholder="Ключ сохранён в этом браузере";
      if (changed && sdkKey && sdkKey !== key) {
        dlg.close();close();return toast("Ключ сохранён. Обновите страницу, чтобы применить его.");
      }
      dlg.close();
      open(base==="hybrid"?"hybrid":"satellite");
    });
    if (key) on("baseRemove",()=>{key="";saveSettings();dlg.close();close();toast("Ключ удалён из браузера.")});
  }
  window.autoTopoSatellite={active,close,planChanged};
  on("basemap",menu);
  on("fit",()=>active()?fitSatellite():fit());
  on("north",()=>active()?fitSatellite():fit());
  const changeZoom = delta => {
    if (!active() || !map) return zoom(delta>0?1.3:1/1.3);
    Promise.resolve(map.setZoom(map.getZoom()+delta,{checkZoomRange:true})).catch(()=>{});
  };
  on("plus",()=>changeZoom(1));
  on("minus",()=>changeZoom(-1));
})();
