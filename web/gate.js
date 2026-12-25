// The guard's screen. Every button still works without this file, it only saves taps.
const $ = id => document.getElementById(id);
const inForm = $("in-form"), outForm = $("out-form"), readout = $("readout");
const hint = readout.textContent;

// Choosing a department also chooses the time its class ends.
inForm.addEventListener("change", e => {
  const box = e.target, other = inForm.elements.other_time;
  const times = [...inForm.querySelectorAll("[name=planned_out]")];
  if (box.name === "department") {
    other.value = "";
    times.forEach(t => t.checked = t.value === box.dataset.usual);
  }
  if (box.name === "planned_out") other.value = "";
  if (box.name === "other_time" && box.value) times.forEach(t => t.checked = false);
  other.required = !times.some(t => t.checked);  // class is already over, so a time must be typed
});

// Tap an empty spot to choose it by hand. Tap a parked bike when it is leaving.
let chosen = "";
function choose(spot) {
  chosen = inForm.elements.spot.value = spot;
  $("chosen").hidden = !spot;
  $("chosen").textContent = spot ? "Chosen by hand: " + spot : "";
  if (spot) {
    const clear = Object.assign(document.createElement("button"), { type: "button", textContent: "Clear" });
    clear.onclick = () => choose("");
    $("chosen").append(clear);
  }
  mark();
}
// Typing f b9 means F-B09.
function tidy(typed) {
  const [, floor, row, number] = typed.toUpperCase().match(/^\W*([GF])\W*([A-E])\W*(\d{1,2})\W*$/) || [];
  return number ? `${floor}-${row}${number.padStart(2, "0")}` : "";
}
function mark() {
  document.querySelectorAll("#map .picked").forEach(i => i.classList.remove("picked"));
  const spot = $("mode-out").checked ? tidy(outForm.elements.spot.value) : chosen;
  if (spot) document.querySelector(`#map [data-spot="${CSS.escape(spot)}"]`)?.classList.add("picked");
}
$("map").addEventListener("click", e => {
  const { spot, bike } = e.target.dataset;
  if (!spot) return;
  $(bike ? "mode-out" : "mode-in").checked = true;
  if (bike) {
    outForm.elements.spot.value = spot;
    $("leaving").textContent = bike;
    mark();
  } else choose(spot === chosen ? "" : spot);
  $(bike ? "leaving" : "chosen").scrollIntoView({ block: "nearest" });  // on a phone the form is above the map
});
for (const id of ["mode-in", "mode-out"]) $(id).addEventListener("change", mark);
outForm.elements.spot.addEventListener("input", () => {
  const spot = tidy(outForm.elements.spot.value);
  const box = spot && document.querySelector(`#map [data-spot="${spot}"]`);
  $("leaving").textContent = box ? box.dataset.bike || "No bike is parked there" : "";
  if (box) $("see-" + spot[0]).checked = $("see-" + spot[2]).checked = true;  // a phone shows one row
  mark();
});
$("map").addEventListener("mouseover", e => {
  const { spot, bike } = e.target.dataset;
  readout.textContent = spot ? `${spot}: ${bike || "empty"}` : hint;
});
$("map").addEventListener("mouseleave", () => readout.textContent = hint);

// Every 5 seconds, refresh the map and the table but not the boxes being typed in.
// The online demo turns this off, because nobody else can change a visitor's copy.
if (document.body.dataset.refresh !== "off") setInterval(async () => {
  try {
    const answer = await fetch(location.pathname + location.search);
    const fresh = new DOMParser().parseFromString(await answer.text(), "text/html");
    if (!fresh.getElementById("map")) { location = "/login"; return; }
    for (const id of ["map", "leaving-table"]) {
      const now = $(id), next = fresh.getElementById(id);
      if (now.dataset.last !== next.innerHTML) { now.innerHTML = now.dataset.last = next.innerHTML; }
    }
    if (chosen && document.querySelector(`#map [data-spot="${chosen}"]`)?.dataset.bike) choose("");
    mark();
    document.title = "PES bike parking";
  } catch { document.title = "NOT CONNECTED"; }
}, 5000);
