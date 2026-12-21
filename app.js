const $ = (s) => document.querySelector(s),
  el = (id) => $("#" + id),
  all = (s) => [...document.querySelectorAll(s)],
  on = (id, f) => (el(id).onclick = f),
  esc = (s) =>
    String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;"),
  icon = (n) => '<i data-lucide="' + n + '"></i>',
  icons = () => lucide.createIcons(),
  dlg = $("dialog"),
  canvas = $("canvas"),
  ctx = canvas.getContext("2d");
let data,
  id,
  hist,
  W,
  H,
  z,
  x,
  y,
  mode = "topo",
  tool = "",
  points = [],
  drag,
  hidden = new Set(["CONFLICTS","RELIEF_CONTOURS"]),
  timer,
  upload = {},
  polygon = null,
  boundary = "circle",
  busy = false,
  paths = [];
const names = {
  DIMENSIONS: "Габариты, м",
  VERTICES: "Номера вершин",
  GRID: "Координатная сетка",
  BUILDINGS: "Здания",
  BUILDINGS_MINOR: "Малые строения",
  BUILDING_ROOFS: "Кровли",
  BUILDING_ENTRANCES: "Входы",
  GREEN_AREAS: "Зелёные зоны",
  LAWNS: "Газоны",
  SHRUBS: "Кустарники",
  CROWNS: "Кроны · проверить",
  TREES: "Деревья",
  TREE_ROWS: "Ряды деревьев",
  SLOPES: "Откосы",
  PARKING_AREAS: "Парковки",
  PARKING_SPACES: "Машино-места",
  ROAD_AXIS: "Оси дорог",
  ROAD_SURFACE: "Покрытия",
  SERVICE_ROADS: "Проезды",
  FOOTPATHS: "Дорожки",
  SIDEWALKS: "Тротуары",
  STAIRS: "Лестницы",
  FENCES: "Ограждения",
  GATES: "Ворота",
  BARRIERS: "Барьеры",
  PLAYGROUNDS: "Детские площадки",
  SPORT_AREAS: "Спортплощадки",
  STREET_FURNITURE: "Благоустройство",
  RETAINING_WALLS: "Подпорные стены",
  WATER: "Вода",
  CADASTRE_PARCELS: "Участки",
  CONFLICTS: "Конфликты",
  PROJECT_BOUNDARY: "Область обработки",
  ADDRESS_TEXT: "Номера домов",
  STREET_TEXT: "Улицы",
  OTHER_TEXT: "Другие подписи",
  CADASTRE_TEXT: "Номера участков",
  APPROXIMATE: "Расчётные контуры",
  LIGHTING: "Освещение",
  UTILITIES: "Сети",
  RELIEF_CONTOURS: "Горизонтали",
  RELIEF_POINTS: "Высотные отметки",
  CADASTRE_BUILDINGS: "Кадастровые здания",
};
const src = {
    osm: "OpenStreetMap",
    buildings: "Overture · Здания",
    transportation: "Overture · Транспорт",
    cad: "НСПД · Участки",
    file: "Загруженные материалы",
    canopy: "Спутниковые кроны · Meta/WRI",
    dem: "Модель рельефа · Mapzen",
    manual: "Ручное нанесение",
    terrain: "Расчёт по горизонталям",
    project: "Параметры проекта",
  },
  styles = {
    topo: "Топоплан",
    color: "Цветной план",
    mono: "Монохромный",
    cad: "Кадастровый",
    combined: "Комбинированный",
  };
function toast(s) {
  clearTimeout(timer);
  el("toast").textContent = s;
  el("toast").hidden = false;
  timer = setTimeout(() => (el("toast").hidden = true), 5000);
}
function modal(title, html) {
  dlg.innerHTML =
    '<div class="row"><h3>' +
    esc(title) +
    '</h3><button id="close">' +
    icon("x") +
    "</button></div>" +
    html;
  on("close", () => dlg.close());
  icons();
  if (!dlg.open) dlg.showModal();
}
dlg.onclick = (e) => {
  if (e.target === dlg && e.offsetX < 0) dlg.close();
};
function items(list, fn) {
  all("dialog .item").forEach(
    (b, i) =>
      (b.onclick = () => {
        dlg.close();
        fn(list[i], i);
      }),
  );
}
function item(s, i = "chevron-right", end = "") {
  return (
    '<button class="item">' +
    icon(i) +
    '<span class="grow">' +
    s +
    "</span>" +
    end +
    "</button>"
  );
}
function page(p) {
  all("section").forEach((s) => (s.hidden = s.id != p));
  all("nav button").forEach((b) =>
    b.classList.toggle("active", b.dataset.page == p),
  );
}
all("nav button").forEach((b) => (b.onclick = () => page(b.dataset.page)));
on("menu", () => $("aside").classList.toggle("open"));
function layers() {
  const count = data.report.layers,
    keys = [
      ...new Set([
        ...Object.keys(count),
        ...paths
          .filter((a) => (a[7] || a[0] == "GRID") && data.index[a[1]].inside)
          .map((a) => a[0]),
      ]),
    ];
  el("layers").innerHTML =
    '<article><div class="row"><b>Слои плана</b><button id="show">Показать все</button></div>' +
    keys
      .map((k) => {
        let a = paths.find((i) => i[0] == k);
        return (
          '<label><input type="checkbox" value="' +
          k +
          '" ' +
          (hidden.has(k) ? "" : "checked") +
          '><span class="swatch" style="border-color:#' +
          (a?.[3] || "aaa") +
          ";background:#" +
          (a?.[4] || "fff") +
          '"></span><span class="grow">' +
          esc(names[k] || k) +
          "</span><small>" +
          (count[k] || "") +
          "</small></label>"
        );
      })
      .join("") +
    '<button id="editTerrain">Деревья и откосы</button><p>Коричневые бровки рассчитаны по горизонталям. Штрихи направлены вниз.</p>' +
    "<p>Пунктир оранжевого цвета обозначает приближённую геометрию. Толщина линии оси не задаёт ширину дороги.</p></article>";
  on("editTerrain",()=>el("mark").click());
  all("#layers input").forEach(
    (b) =>
      (b.onchange = () => {
        b.checked ? hidden.delete(b.value) : hidden.add(b.value);
        draw();
      }),
  );
  on("show", () => {
    hidden.clear();
    layers();
    draw();
  });
}
function sources() {
  el("sources").innerHTML =
    "<article><h3>Данные для сбора</h3>" +
    Object.keys(src)
      .slice(0, 3)
      .map((k) => {
        let r = data.report.sources[k];
        return (
          '<label><input type="checkbox" value="' +
          k +
          '" ' +
          (data.cfg.sources.includes(k) ? "checked" : "") +
          ">" +
          src[k] +
          "</label><small>" +
          (r
            ? {
                cache: "Сохранённая копия",
                online: "Получено",
                error: "Недоступно",
              }[r.status] +
              " · " +
              r.date.slice(0, 10) +
              (r.error ? " · Ошибка загрузки" : "")
            : "Не запрашивался") +
          "</small>"
        );
      })
      .join("") +
    '</article><article><label><input type="checkbox" id="refresh">Обновить OSM из сети</label><label><input type="checkbox" id="merge">Дополнить текущую версию</label><p>Объекты исходной версии сохраняются при дополнении того же адреса. Отключите эту опцию для нового сбора.</p><button id="parcel">' +
    icon("scan") +
    "По границам участка</button></article>";
  on("parcel", () => {
    setArea("parcel");
    toast(
      "Границы из GeoJSON. Укажите буфер и сформируйте план.",
    );
    page("settings");
  });
}
function setArea(m) {
  boundary = m;
  extentHint();
  all("#area button").forEach((b) =>
    b.classList.toggle("active", b.dataset.mode == m),
  );
  $(".range").style.display = ["circle", "box"].includes(m) ? "flex" : "none";
  if (m != "poly") polygon = null;
}
function extentHint() {
  const d = 2 * (Number(el("radius").value) + Number(el("buffer").value));
  el("extentHint").textContent =
    boundary == "box"
      ? "От центра до края · с буфером " + d + " × " + d + " м"
      : boundary == "circle"
        ? "Диаметр с буфером " + d + " м"
        : boundary == "parcel"
          ? "По границам участка"
          : "По выбранному контуру";
}
el("buffer").oninput = extentHint;
function slider() {
  extentHint();
  el("slider").value = el("radius").value;
  el("slider").style.setProperty(
    "--progress",
    ((el("slider").value - 10) / 490) * 100 + "%",
  );
}
el("scale").onchange = redrawStyle;
el("slider").oninput = () => {
  el("radius").value = el("slider").value;
  slider();
};
el("radius").oninput = slider;
async function openPlan(ver) {
  hist = await api("history");
  let next = ver || hist[0]?.id;
  if (!next) return build();
  const preset = hist.find((v) => v.id == next)?.cfg?.sheetScale;
  if (preset) el("scale").value = preset;
  let result = await api(
    "map/" + next + "?mode=" + mode + "&scale=" + el("scale").value,
  );
  data = result;
  id = next;
  const c = data.cfg;
  for (let k of ["q", "cad", "radius", "buffer"]) el(k).value = c[k];
  el("title").textContent = c.q || c.filename;
  el("crs").textContent = "EPSG:" + data.report.epsg;
  polygon = c.polygon;
  setArea(polygon ? "poly" : c.mode);
  slider();
  updatePaths();
  upload = {};
  el("import").innerHTML = icon("upload") + "Загрузить файл";
  icons();
  layers();
  sources();
  fit();
  setTool("");
}
function fit() {
  W = canvas.clientWidth;
  H = canvas.clientHeight;
  let d = devicePixelRatio;
  canvas.width = W * d;
  canvas.height = H * d;
  x = W / 2;
  y = H / 2 - 19;
  z = Math.min(W * 0.86, H * 0.785) / (data?.report.span || 300);
  draw();
}
new ResizeObserver(fit).observe(canvas);
function visible(a) {
  return (
    !hidden.has(a[0]) &&
    !(hidden.has(data.index[a[1]]?.layer) && a[0] != "GRID") &&
    !(
      a[0] == "ADDRESS_TEXT" &&
      hidden.has("NEIGHBOURS") &&
      !data.index[a[1]].target
    ) &&
    (mode != "cad" || /^(CADASTRE|PROJECT|BUILDING|ADDRESS)/.test(a[0]))
  );
}
function draw() {
  if (!data) return;
  window.autoTopoSatellite?.planChanged();
  const c = ctx,
    d = devicePixelRatio;
  c.setTransform(d, 0, 0, d, 0, 0);
  c.fillStyle = "#fafbf8";
  c.fillRect(0, 0, W, H);
  c.save();
  c.translate(x, y);
  c.scale(z, z);
  c.lineJoin = "round";
  c.lineCap = "round";
  const area = paths.find((a) => a[0] == "PROJECT_BOUNDARY")?.[9];
  c.lineWidth = 0.65 / z;
  c.strokeStyle = "#e4e9e6";
  if (mode != "topo") {
    let step = z > 4 ? 10 : z > 1.5 ? 25 : 50;
    c.beginPath();
    for (let i = Math.floor(-x / z / step) * step; i < (W - x) / z; i += step) {
      c.moveTo(i, -y / z);
      c.lineTo(i, (H - y) / z);
    }
    for (let i = Math.floor(-y / z / step) * step; i < (H - y) / z; i += step) {
      c.moveTo(-x / z, i);
      c.lineTo((W - x) / z, i);
    }
    c.stroke();
  }
  for (let a of paths) {
    let [l, k, r, col, fill, w, dash, name, size, path] = a;
    if (!visible(a) || l == "PROJECT_BOUNDARY") continue;
    if (name) {
      let target = data.index[k].target,
        road = l == "STREET_TEXT";
      let fs = Math.max(
        target ? 15 : road ? 11 : 9,
        Math.min(
          target ? 26 : 16,
          size *
            z *
            1.14 *
            Math.min(1.6, Math.max(0.5, el("scale").value / 500)),
        ),
      );
      if (mode == "topo") {
        if (l == "VERTICES" && size * z < 7) continue;
        if (!target && !road && size * z < 3.1) continue;
        fs = Math.min(
          28,
          Math.max(
            l == "DIMENSIONS"
              ? 11
              : l == "VERTICES"
                ? 7
                : target && !/(эт\.|Ж$)/.test(name)
                  ? 12
                  : 7,
            size * z,
          ),
        );
        if (/(эт\.|Ж$)/.test(name) && size * z < 4) continue;
      } else if (z < 1.15 && !target && !road) continue;
      c.save();
      c.translate(...r[0][0]);
      c.scale(1 / z, 1 / z);
      c.font = (target ? 700 : road ? 600 : 500) + " " + fs + "px G";
      c.textAlign = "center";
      c.textBaseline = "middle";
      if (mode == "topo") {
        c.rotate((-a[10] * Math.PI) / 180);
        c.font = (l == "DIMENSIONS" || target ? 600 : 500) + " " + fs + "px G";
        if (road || l == "DIMENSIONS") {
          c.strokeStyle = "white";
          c.lineWidth = 3;
          c.setLineDash([]);
          c.strokeText(name, 0, 0);
        }
      } else if (road) {
        let line = paths.find((b) => b[1] == k && !b[7])?.[2][0];
        if (line) {
          let v = line.at(-1),
            u = line[0];
          c.rotate(Math.atan((v[1] - u[1]) / (v[0] - u[0])));
        }
        c.lineWidth = 4;
        c.strokeStyle = "#fafbf8";
        c.setLineDash([]);
        c.strokeText(name, 0, 0);
      }
      c.fillStyle =
        mode == "topo"
          ? "#" + col
          : target && mode != "mono"
            ? "white"
            : l == "OTHER_TEXT"
              ? "#63829c"
              : "#3e505b";
      c.fillText(name, 0, 0);
      c.restore();
      continue;
    }
    if (fill) {
      c.fillStyle = mode == "mono" ? "#e7e9ea" : "#" + fill;
      c.fill(path, "evenodd");
    }
    c.setLineDash(dash ? dash.split(" ").map(Number) : []);
    {
      c.strokeStyle = mode == "mono" ? "#46525b" : "#" + col;
      c.lineWidth = Math.max(
        0.78 / z,
        w * (mode == "combined" && l.startsWith("CADASTRE") ? 2 : 1),
      );
      c.stroke(path);
    }
  }
  if (area && !hidden.has("PROJECT_BOUNDARY")) {
    const mask = new Path2D();
    mask.rect(-x / z, -y / z, W / z, H / z);
    mask.addPath(area);
    c.fillStyle = "rgba(249,251,250,.49)";
    c.fill(mask, "evenodd");
    c.lineWidth = 2 / z;
    c.strokeStyle = mode == "mono" ? "#333" : "#009881";
    c.setLineDash([9 / z, 6 / z]);
    c.stroke(area);
  }
  if (points.length) {
    c.setLineDash([]);
    c.strokeStyle = c.fillStyle = "#1667d4";
    c.lineWidth = 2 / z;
    c.beginPath();
    points.forEach(([u, v], i) => (i ? c.lineTo(u, v) : c.moveTo(u, v)));
    if(tool!=="trees") c.stroke();
    if(tool==="bank"){
      const sign=el("side").dataset.side==="left"?-1:1;
      for(let i=1;i<points.length;i++){
        const [u,v]=points[i-1], dx=points[i][0]-u, dy=points[i][1]-v;
        const len=Math.hypot(dx,dy);
        for(let j=0;(j+.5)*6/z<len;j++){
          const f=(j+.5)*6/z/len, h=sign*(j%2?6:12)/z/len;
          c.beginPath();c.moveTo(u+dx*f,v+dy*f);c.lineTo(u+dx*f-dy*h,v+dy*f+dx*h);c.stroke();
        }
      }
    }
    for (let [u, v] of points) {
      c.beginPath();
      c.arc(u, v, 4 / z, 0, 7);
      c.fill();
    }
  }
  c.restore();
  let dist =
    [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000, 2000].find(
      (i) => i * z >= 55,
    ) || 2000;
  el("meter").style.width = dist * z + "px";
  el("meter").textContent = dist + " м";
  coords(0, 0);
}
document.fonts.ready.then(draw);
function coords(u, v) {
  if (data)
    el("coords").textContent =
      (data.report.center[0] + u).toFixed(1) +
      " E   " +
      (data.report.center[1] - v).toFixed(1) +
      " N";
}
function zoom(f, u = W / 2, v = H / 2) {
  if (z * f > 65 || z * f < 0.06) return;
  x = u + (x - u) * f;
  y = v + (y - v) * f;
  z *= f;
  draw();
}
on("fit", fit);
on("north", fit);
on("plus", () => zoom(1.3));
on("minus", () => zoom(1 / 1.3));
canvas.onwheel = (e) => {
  e.preventDefault();
  zoom(e.deltaY < 0 ? 1.16 : 1 / 1.16, e.offsetX, e.offsetY);
};
canvas.onpointerdown = (e) => {
  canvas.setPointerCapture(e.pointerId);
  drag = [e.offsetX, e.offsetY, x, y];
};
canvas.onpointermove = (e) => {
  if (drag) {
    x = drag[2] + e.offsetX - drag[0];
    y = drag[3] + e.offsetY - drag[1];
    draw();
  }
  coords((e.offsetX - x) / z, (e.offsetY - y) / z);
};
canvas.onpointercancel = () => (drag = null);
function setTool(t) {
  if (t && window.autoTopoSatellite?.active()) window.autoTopoSatellite.close();
  tool = t;
  points = [];
  canvas.style.cursor = t ? "crosshair" : "grab";
  $("aside").classList.remove("open");
  el("tip").hidden = !t;
  if (t) {
    el("tip").innerHTML =
      "<span>" +
      {
        measure: "Выберите точки · Shift без привязки",
        poly: "Отметьте вершины",
        trees: "Укажите стволы деревьев",
        bank: "Проведите верхнюю бровку",
        locate: "Укажите центр на карте",
      }[t] +
      "</span> " +
      (t==="bank"?'<button id="side" data-side="right">Спуск справа ⇄</button>':"")+
      (["trees","bank"].includes(t)?'<button id="undoMark">Назад</button><button id="saveMark">Сохранить</button>':"")+
      (t == "poly" ? '<button id="done">Готово</button>' : "") +
      '<button id="stop">✕</button>';
    if(t==="bank")on("side",()=>{
      const b=el("side"),left=b.dataset.side==="right";
      b.dataset.side=left?"left":"right";
      b.textContent=left?"Спуск слева ⇄":"Спуск справа ⇄";draw();
    });
    if(["trees","bank"].includes(t)){
      on("undoMark",()=>{points.pop();draw()});
      on("saveMark",async()=>{
        if(busy)return;
        if(points.length<(t==="trees"?1:2))return toast(t==="trees"?"Укажите дерево":"Нужны две точки бровки");
        busy=true;
        const layer=t==="trees"?"TREES":"SLOPES", view=[x,y,z];
        try{
          const plan=await compute("mark",{layer,points,side:el("side")?.dataset.side||"right",plan:await loadPlan(id),id:crypto.randomUUID()});
          await savePlan(plan); hidden.delete(layer);await openPlan(plan.id);
          [x,y,z]=view;draw();toast("Сохранена новая версия плана");
        }finally{busy=false}
      });
    }
    on("stop", () => {
      if (tool == "poly") setArea("circle");
      setTool("");
    });
    if (t == "poly")
      on("done", async () => {
        if (points.length < 3) return toast("Нужно хотя бы три точки");
        polygon = await convert();
        setTool("");
        build();
      });
  }
  draw();
}
async function convert() {
  return api("coordinates/" + id, points);
}
on("mark",()=>{
  if(!data)return;
  modal("Деревья и откосы",
    item("Расставить деревья","map-pin")+item("Нанести бровку откоса","pencil")+
    item("Загрузить горизонтали GeoJSON","upload")+
    item("Определить рельеф и кроны","scan")+
    "<p>Кроны во Владивостоке показаны пунктиром. Проверьте их по месту. Рельеф с шагом около 28 м подходит для общей оценки склонов.</p>"+
    "<p>Штрихи показывают сторону спуска. Коричневые откосы рассчитаны по сближению горизонталей при уклоне от 1:3. Проверьте их на местности.</p><small>Нажмите на пунктирную крону, чтобы принять или исключить её. Горизонтали скрыты по умолчанию. Включите их на вкладке «Слои».</small>");
  items(["trees","bank","contours","analyse"],t=>{
    if(t==="analyse")return analyseCurrent();
    if(t!=="contours")return setTool(t);
    el("import").click();el("layer").value="RELIEF_CONTOURS";
  });
});
on("measure", () => setTool(tool == "measure" ? "" : "measure"));
on("locate", () => setTool(tool == "locate" ? "" : "locate"));
all("#area button").forEach(
  (b) =>
    (b.onclick = () => {
      setArea(b.dataset.mode);
      if (boundary == "poly") setTool("poly");
    }),
);
canvas.onpointerup = async (e) => {
  if (!drag || !data) return;
  let moved = Math.hypot(e.offsetX - drag[0], e.offsetY - drag[1]);
  drag = null;
  if (moved > 4) return;
  let u = (e.offsetX - x) / z,
    v = (e.offsetY - y) / z;
  if (tool) {
    let snapped = false;
    if (tool == "measure" && !e.shiftKey) {
      let nearest = 9;
      const origin = [u, v];
      for (const a of paths) {
        if (
          !visible(a) ||
          a[7] ||
          ![
            "BUILDINGS",
            "BUILDINGS_MINOR",
            "CADASTRE_PARCELS",
            "PARKING_AREAS",
            "FOOTPATHS",
            "SERVICE_ROADS",
            "ROAD_AXIS",
            "RETAINING_WALLS",
            "FENCES",
          ].includes(a[0])
        )
          continue;
        for (const ring of a[2])
          for (const point of ring) {
            const d =
              z * Math.hypot(origin[0] - point[0], origin[1] - point[1]);
            if (d < nearest) {
              nearest = d;
              [u, v] = point;
              snapped = true;
            }
          }
      }
    }
    points.push([u, v]);
    draw();
    if (tool == "measure")
      $("#tip span").textContent =
        points
          .reduce(
            (s, [x, y], i) =>
              i
                ? s + Math.hypot(x - points[i - 1][0], y - points[i - 1][1])
                : 0,
            0,
          )
          .toFixed(2) +
        " м" +
        (snapped ? " · по вершине" : "");
    if (tool == "locate") {
      let [[lon, lat]] = await convert();
      el("q").value = lat.toFixed(7) + ", " + lon.toFixed(7);
      el("cad").value = "";
      setArea("circle");
      setTool("");
      build();
    }
    return;
  }
  ctx.save();
  ctx.resetTransform();
  ctx.lineWidth = 6 / z;
  ctx.setLineDash([]);
  let a = paths
    .slice()
    .reverse()
    .find(
      (a) =>
        !a[7] &&
        a[0] != "PROJECT_BOUNDARY" &&
        visible(a) &&
        ((a[4] && ctx.isPointInPath(a[9], u, v, "evenodd")) ||
          ctx.isPointInStroke(a[9], u, v)),
    );
  ctx.restore();
  if (a) {
    let o = data.index[a[1]];
    if(o.src==="canopy"){
      modal("Возможное дерево",
        "<p>Высота по модели около "+esc(o.p["Высота кроны по модели, м"])+" м. Проверьте положение ствола. Для уточнения можно поставить дерево вручную.</p>"+
        item("Принять как дерево","check")+item("Исключить точку","x"));
      items(["accept","reject"],async action=>{
        if(busy)return;
        busy=true;
        const view=[x,y,z];
        try{
          const plan=await compute("review",{plan:await loadPlan(id),keyId:o.id,action,id:crypto.randomUUID()});
          await savePlan(plan);
          if(action==="accept")hidden.delete("TREES");
          await openPlan(plan.id);[x,y,z]=view;draw();
          toast(action==="accept"?"Добавлено в слой деревьев":"Точка исключена");
        }finally{busy=false}
      });
      return;
    }
    modal(
      names[o.layer] || o.layer,
      "<p>" +
        esc(src[o.src]) +
        " · " +
        esc(o.id) +
        " · Класс " +
        o.grade +
        "</p>" +
        metricText(o.metrics) +
        (o.metrics?.area_m2
          ? "<small>Полный контур по карте. Размеры требуют проверки на местности.</small>"
          : "") +
        Object.entries(o.p)
          .map(
            ([k, v]) =>
              "<p><b>" +
              esc(k) +
              "</b> " +
              esc(typeof v == "object" ? JSON.stringify(v) : v) +
              "</p>",
          )
          .join(""),
    );
  }
};
async function build() {
  if (busy) return;
  busy = true;
  $("aside").classList.remove("open");
  el("build").textContent = "Идёт сбор данных…";
  $("#status span").textContent = "Обработка…";
  try {
    let q = el("q").value.trim(),
      same = q == data?.cfg.q;
    if (data && !q && !upload.upload && el("cad").value.trim())
      q = el("cad").value.trim();
    let cfg = data
      ? {
          q,
          cad: el("cad").value.trim(),
          radius: +el("radius").value,
          buffer: +el("buffer").value,
          mode: polygon ? "circle" : boundary,
          polygon,
          sources: all("#sources input[value]:checked").map((i) => i.value),
          refresh: el("refresh").checked,
          merge: el("merge").checked,
          parent: same ? id : "",
          ...upload,
        }
      : {};
    let plan = await api("projects", cfg);
    let info="";
    if(el("autoTerrain").checked){
      el("build").textContent="Анализ рельефа и крон…";
      try{
        [plan,info]=await enrich(plan,true);
      }catch(err){console.error(err);info="План сохранён. Анализ не выполнен."}
    }
    hidden = new Set(["CONFLICTS","RELIEF_CONTOURS"]);
    await savePlan(plan);
    await openPlan(plan.id);
    if(info)return toast(info);
    toast(
      data.report.sources.cad?.error
        ? "План готов. Границы участка не получены."
        : "План сохранён в этом браузере",
    );
  } finally {
    busy = false;
    el("build").innerHTML = icon("layers-3") + "Сформировать план";
    $("#status span").textContent = "План готов";
    icons();
  }
}
window.onunhandledrejection = (e) => {
  toast(e.reason.message);
  console.error(e.reason);
};
on("build", build);
on("clear", () => {
  el("q").value = el("cad").value = "";
  el("q").focus();
});
el("q").oninput = () => {
  if (data && el("cad").value == data.cfg.cad && el("q").value != data.cfg.q)
    el("cad").value = "";
};
el("q").onkeydown = (e) => {
  if (e.key == "Enter") build();
};
on("style", () => {
  modal(
    "Оформление плана",
    Object.entries(styles)
      .map(([k, s]) => item(s, "map", mode == k ? icon("check") : ""))
      .join(""),
  );
  items(Object.keys(styles), (k) => {
    mode = k;
    el("legend").hidden = k != "topo";
    $("#style span").textContent = styles[k];
    redrawStyle();
  });
});
function report() {
  let r = data.report,
    ref = r.reference;
  modal(
    "Отчёт о плане",
    "<b>" +
      esc(el("title").textContent) +
      "</b><p>Площадь области " +
      r.measurements.area_m2.toLocaleString("ru-RU") +
      " м²</p>" +
      r.measurements.buildings
        .map((b) => "<b>Дом " + esc(b.number) + "</b>" + metricText(b))
        .join("") +
      "<small>" +
      esc(r.measurements.method) +
      "</small><p>EPSG:" +
      r.epsg +
      " · Метрические координаты<br>Объектов в области без рамки — " +
      (Object.values(r.layers).reduce((a, b) => a + b, 0) - 1) +
      "<br>Совпадений — " +
      r.duplicates +
      " · Конфликтов — " +
      r.conflicts.length +
      "<br>Добавлено — " +
      r.added +
      " · Вышло из области или удалено — " +
      r.removed +
      "<br>Исправлено геометрий — " +
      r.fixed +
      "</p>" +
      Object.entries(r.sources)
        .map(
          ([k, v]) =>
            "<p><b>" +
            esc(src[k]) +
            "</b> · " +
            {
              cache: "кэш",
              online: "из сети",
              error: "недоступно",
              import: "импорт",
            }[v.status] +
            "<br>" +
            esc(v.license) +
            " " +
            esc(v.date?.slice(0, 10)) +
            (v.error ? "<br>" + esc(v.error) : "") +
            "</p>",
        )
        .join("") +
      (data.cfg.cad && !Object.keys(r.parcel).length
        ? '<p class="warn">Участок ' +
          esc(data.cfg.cad) +
          " не подтверждён. Связь со зданиями не установлена.</p>"
        : "") +
      Object.entries(r.parcel)
        .map(
          ([k, v]) =>
            "<p>" +
            esc(k) +
            " · Доля площади зданий внутри участка<br>" +
            Object.entries(v)
              .map(([n, f]) => esc(n) + " — " + (100 * f).toFixed(1) + "%")
              .join(", ") +
            "</p>",
        )
        .join("") +
      (ref
        ? '<p><a href="/reference" target="_blank">Растровый эталон</a> · СКО по опорным точкам ' +
          ref.rmse.toFixed(1) +
          " м. Максимальная контрольная ошибка " +
          Math.max(...ref.check).toFixed(1) +
          " м. Растр исключён.</p>"
        : "") +
      "<p>Нет данных — " +
      r.missing.map((k) => names[k] || esc(k)).join(", ") +
      "</p><p>B — картографическая геометрия, C — приближённая, D — конфликт. Overture может использовать OSM.</p><small>" +
      r.note +
      '</small><button class="primary" id="json">Скачать JSON</button>',
  );
  on("json", () => download("json"));
}
for (let k of ["report", "status", "cadInfo"]) on(k, report);
on("export", () => {
  let options = {
    zip: "Комплект · PNG, DXF, GeoJSON, CSV, отчёт",
    csv: "CSV · Вершины и длины сторон домов",
    png: "PNG · Изображение",
    dxf: "DXF · Чертёж 1:1",
    svg: "SVG · Векторная схема",
    pdf: "PDF · Лист 1:" + el("scale").value,
    geojson: "GeoJSON · WGS 84",
    json: "JSON · Отчёт",
  };
  modal(
    "Экспорт",
    "<p>Чертёж ограничен областью обработки. Слои ГИС сохраняют исходные атрибуты.</p>" +
      Object.entries(options)
        .map(([k, v]) => item(v, k == "zip" ? "package" : "file-down"))
        .join(""),
  );
  items(Object.keys(options), download);
});
function historyList(projects) {
  let list = projects
    ? hist.filter((v, i) => hist.findIndex((t) => t.cfg.q == v.cfg.q) == i)
    : hist.filter((v) => v.cfg.q == data.cfg.q);
  modal(
    projects ? "Проекты" : "История версий",
    (projects
      ? '<button id="new" class="primary">' +
        icon("plus") +
        "Новый проект</button><br>"
      : "") +
      list
        .map((v) =>
          item(
            esc(v.cfg.q || v.cfg.filename) +
              "<br><small>" +
              new Date(v.date).toLocaleString("ru") +
              " · " +
              (v.cfg.mode == "box"
                ? "Квадрат " + 2 * v.cfg.radius + " м"
                : "Радиус " + v.cfg.radius + " м") +
              (v.cfg.sheetScale ? " · 1:" + v.cfg.sheetScale : "") +
              "</small>",
            "folder",
            v.id == id ? icon("check") : "",
          ),
        )
        .join(""),
  );
  if (projects)
    on("new", () => {
      dlg.close();
      page("settings");
      $("aside").classList.add("open");
      el("clear").click();
      setArea("circle");
      el("merge").checked = false;
      toast("Укажите адрес нового проекта");
    });
  items(list, (v) => openPlan(v.id));
}
on("history", () => historyList(false));
on("project", () => historyList(true));
on("import", () => {
  modal(
    "Добавление геометрии",
    '<p>GeoJSON в WGS 84. Для отдельного плана очистите адрес. Для добавления к текущей схеме сохраните адрес. Для горизонталей нужны линии с высотой ele в метрах или постоянной Z.</p><input type="file" id="file"><label>Слой для объектов без категории</label><select id="layer">' +
      Object.entries(names)
        .filter(([k]) => !k.endsWith("TEXT") && !["CROWNS","GRID","VERTICES","DIMENSIONS","PROJECT_BOUNDARY"].includes(k))
        .map(([k, v]) => '<option value="' + k + '">' + v + "</option>")
        .join("") +
      '</select><button class="primary" id="accept">Добавить к параметрам</button>',
  );
  on("accept", () => {
    let f = el("file").files[0];
    if (!f) return el("file").click();
    if (f.size > 20e6) return alert("Ограничение 20 МБ");
    let r = new FileReader();
    r.onload = () => {
      upload = {
        filename: f.name,
        upload: r.result.split(",")[1],
        layer: el("layer").value,
        crs: 4326,
      };
      el("merge").checked=!!el("q").value && el("q").value===data.cfg.q;
      page("settings"); $("aside").classList.add("open");
      toast("Файл выбран. Нажмите «Сформировать план».");
      el("import").textContent = f.name.slice(0, 30);
      dlg.close();
    };
    r.readAsDataURL(f);
  });
});
on("help", () => {
  let cmds = [
    "Покажи только здания и участки",
    "Покажи все слои",
    "Убери подписи соседних домов",
    "Проверь лестницы",
    "Расширь территорию на 50 м",
    "Сравни с предыдущей версией",
    "Верни предыдущую версию",
    "Выдай PNG и DXF",
  ];
  modal(
    "Команды GeoPlan",
    "<p>Локальные команды на русском языке</p>" +
      cmds.map((s) => item(s, "sparkles")).join(""),
  );
  items(cmds, (s) => {
    el("command").value = s;
    el("command").focus();
  });
});
$("form").onsubmit = async (e) => {
  e.preventDefault();
  let s = el("command").value.trim().toLowerCase();
  el("command").value = "";
  if (!s) return el("help").click();
  let parsed = await api("interpret", { text: s });
  s = parsed.command.toLowerCase();
  if (parsed.fallback)
    toast("Модель недоступна, используются локальные команды");
  if (/сравни|верни|восстанов/.test(s)) {
    if (!data.parent) return toast("Это первая версия проекта");
    if (!s.includes("сравни"))
      return openPlan(
        (await api("restore/" + data.parent + "?parent=" + id, {})).id,
      );
    let old = await api("map/" + data.parent),
      a = old.report.layers,
      b = data.report.layers;
    modal(
      "Сравнение версий",
      "<p>Предыдущая → текущая</p>" +
        [...new Set([...Object.keys(a), ...Object.keys(b)])]
          .map(
            (k) =>
              "<p>" +
              esc(names[k] || k) +
              " · " +
              (a[k] || 0) +
              " → " +
              (b[k] || 0) +
              "</p>",
          )
          .join(""),
    );
    return;
  }
  if (/png|dxf|pdf|svg|geojson/.test(s))
    return download(
      s.includes("png") && s.includes("dxf")
        ? "zip"
        : s.match(/png|dxf|pdf|svg|geojson/)[0],
    );
  if (/расшир|увелич/.test(s) && s.match(/\d+/)) {
    el("buffer").value = +el("buffer").value + Number(s.match(/\d+/)[0]);
    return build();
  }
  if (/сделай|создай|построй/.test(s)) {
    let cad = s.match(/\d+:\d+:\d+:\d+/)?.[0];
    el("q").value = s
      .replace(
        /^(сделай|создай|построй) *(подоснову|план|проект)? *(для благоустройства)? *(по |для )?/,
        "",
      )
      .split(/,? кадастров|\. добавь/)[0]
      .trim();
    el("cad").value = cad || "";
    setArea("circle");
    return build();
  }
  if (s.includes("отчёт") || s.includes("отчет")) return report();
  if (s.includes("сосед")) hidden.add("NEIGHBOURS");
  else if (s.includes("все") || s.includes("всё"))
    hidden = new Set(["CONFLICTS"]);
  else {
    let keys = Object.keys(data.report.layers).concat([
      "ADDRESS_TEXT",
      "OTHER_TEXT",
      "STREET_TEXT",
      "CADASTRE_TEXT",
    ]);
    let matches = keys.filter(
      (k) =>
        [...s.matchAll(/[а-яё]{4,}/g)].some((m) =>
          (names[k] || "").toLowerCase().includes(m[0].slice(0, 4)),
        ) ||
        (/здани/.test(s) && k.startsWith("BUILDING")) ||
        (/подпис/.test(s) && k.endsWith("TEXT")) ||
        (/кадастр/.test(s) && k.startsWith("CADASTRE")),
    );
    if (/кадастр/.test(s) && /добав/.test(s)) {
      el("import").click(); return;
    }
    if (!matches.length) return el("help").click();
    if (/провер|сколько/.test(s))
      return toast(
        matches
          .map((k) => names[k] + " — " + (data.report.layers[k] || 0))
          .join(" · "),
      );
    if (s.includes("только"))
      hidden = new Set(
        keys.filter((k) => !matches.includes(k) && k != "PROJECT_BOUNDARY"),
      );
    else
      for (let k of matches)
        /убери|скрой|отключ/.test(s) ? hidden.add(k) : hidden.delete(k);
  }
  layers();
  draw();
};
icons();
openPlan();

function updatePaths() {
  paths = data.paths.map((a) => {
    let path = new Path2D();
    for (const ring of a[2])
      ring.forEach(([x, y], j) => (j ? path.lineTo(x, y) : path.moveTo(x, y)));
    return [...a.slice(0, 9), path, a[9]];
  });
}
let refreshNumber = 0;
async function redrawStyle() {
  const n = ++refreshNumber,
    key = id;
  const res = await api(
    "map/" + id + "?mode=" + mode + "&scale=" + el("scale").value,
  );
  if (n !== refreshNumber || id !== key) return;
  data = res;
  updatePaths();
  layers();
  draw();
}
function metricText(m) {
  if (!m?.length_m) return "";
  const f = (v) =>
    v.toLocaleString("ru-RU", {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    });
  return (
    "<p><b>Габариты " +
    f(m.length_m) +
    " × " +
    f(m.width_m) +
    " м</b><br>Площадь контура " +
    f(m.area_m2) +
    " м² · Периметр " +
    f(m.perimeter_m) +
    " м</p>"
  );
}

on("legend", async () => {
  if (!data) return;
  toast("Подготовка легенды…");
  const files=await generate(["legend"]);
  el("toast").hidden=true;
  const url=URL.createObjectURL(new Blob([files.legend],{type:"image/svg+xml"}));
  dlg.addEventListener("close",()=>URL.revokeObjectURL(url),{once:true});
  modal("Условные обозначения",'<img style="width:100%" src="'+url+
      '"><small>Картографическая схема. Знаки для объектов без полной характеристики упрощены. Габариты и номера вершин можно отключить в слоях.</small>',
  );
});
