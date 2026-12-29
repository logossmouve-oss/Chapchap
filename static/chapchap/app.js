const API = "/api";
let token = sessionStorage.getItem("chapchap_token");
let currentUser = null;
let selectedEventId = null;
let toastTimer;

const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));
const money = (value, currency = "XAF") => new Intl.NumberFormat("fr-FR", {
  style: "currency", currency, maximumFractionDigits: 0
}).format(Number(value || 0));
function toast(message) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove("show"), 3500);
}
async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Token ${token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(API + path, {...options, headers});
  const type = response.headers.get("content-type") || "";
  const data = type.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const message = data && typeof data === "object" ? (data.detail || JSON.stringify(data)) : data;
    throw new Error(message || `Erreur HTTP ${response.status}`);
  }
  return data;
}
function formData(form) { return Object.fromEntries(new FormData(form).entries()); }
function setSession(user) {
  currentUser = user;
  $("#session-label").textContent = user ? `${user.first_name || user.email} · ${user.role}` : "Visiteur";
  $("#logout-button").hidden = !user;
  $("#auth-panel").hidden = !!user;
  $("#customer-panel").hidden = !user;
  $("#organizer-nav").hidden = !user || !["organizer", "admin"].includes(user.role);
  $("#organizer").hidden = !user || !["organizer", "admin"].includes(user.role);
  $("#scanner").hidden = !user;
  if (user) { loadAccount(); loadMyEvents(); if (["organizer", "admin"].includes(user.role)) loadOrganizerEvents(); }
}
async function loadSession() {
  if (!token) return setSession(null);
  try { setSession(await api("/auth/me/")); }
  catch { token = null; sessionStorage.removeItem("chapchap_token"); setSession(null); }
}
async function loadEvents() {
  const root = $("#events-list");
  try {
    const events = await api("/events/");
    if (!events.length) {
      root.innerHTML = '<p class="muted">Aucun événement publié pour le moment. Revenez bientôt.</p>';
      return;
    }
    root.innerHTML = events.map(event => `
      <article class="event-card">
        <span class="pill">${esc(event.currency)}</span>
        <h3>${esc(event.title)}</h3>
        <p class="event-meta">${esc(event.venue || "Lieu à confirmer")}<br>${new Date(event.starts_at).toLocaleString("fr-FR")}<br>${event.ticket_categories.length} catégorie(s) de billets</p>
        <p class="event-meta">${esc(event.description || "")}</p>
        <button class="button button-primary reserve-button" data-event="${event.id}">Réserver</button>
      </article>`).join("");
    root.querySelectorAll(".reserve-button").forEach(button => button.addEventListener("click", () => reserve(button.dataset.event)));
  } catch (error) { root.innerHTML = `<p class="muted">${esc(error.message)}</p>`; }
}
async function reserve(eventId) {
  if (!currentUser) {
    toast("Connecte-toi ou crée un compte avant de réserver.");
    location.hash = "#account";
    return;
  }
  try {
    const event = await api(`/events/${eventId}/`);
    const categories = event.ticket_categories.filter(item => item.available > 0);
    if (!categories.length) return toast("Aucun billet disponible.");
    const choice = prompt("Catégories disponibles :\n" + categories.map((item, i) => `${i + 1}. ${item.name} — ${money(item.price, event.currency)} · ${item.available} disponible(s)`).join("\n") + "\nEntre le numéro de catégorie :");
    const category = categories[Number(choice) - 1];
    if (!category) return;
    const quantity = Number(prompt("Combien de billets ? (1 à 10)", "1"));
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 10) return toast("Quantité invalide.");
    const order = await api("/reservations/", {
      method: "POST",
      body: JSON.stringify({event_id: event.id, category_id: category.id, quantity, buyer_email: currentUser.email})
    });
    toast(`Réservation créée : ${order.reference}. Elle expire à ${new Date(order.expires_at).toLocaleTimeString("fr-FR")}.`);
    await loadAccount();
  } catch (error) { toast(error.message); }
}
async function loadAccount() {
  if (!currentUser) return;
  try {
    const [orders, tickets] = await Promise.all([api("/my/orders/"), api("/my/tickets/")]);
    $("#orders-list").innerHTML = orders.length ? orders.map(order => `
      <div class="stack-item"><div><strong>${esc(order.reference)}</strong><small>${esc(order.status)} · ${money(order.total_amount, order.currency)}</small></div>
      ${order.status === "pending" ? `<button class="button button-light cancel-order" data-id="${order.id}">Annuler</button>` : ""}
      ${order.status === "paid" ? `<button class="button button-light refund-order" data-id="${order.id}">Demander un remboursement</button>` : ""}
      </div>`).join("") : '<p class="muted">Aucune commande.</p>';
    $("#orders-list").querySelectorAll(".refund-order").forEach(button => button.addEventListener("click", async () => {
      const reason = prompt("Motif de la demande de remboursement :");
      if (!reason) return;
      try { await api(`/orders/${button.dataset.id}/refund/`, {method: "POST", body: JSON.stringify({reason})}); toast("Demande envoyée à l’organisateur."); loadAccount(); }
      catch (error) { toast(error.message); }
    }));
    $("#orders-list").querySelectorAll(".cancel-order").forEach(button => button.addEventListener("click", async () => {
      try { await api(`/my/orders/${button.dataset.id}/cancel/`, {method: "POST"}); toast("Réservation annulée."); loadAccount(); }
      catch (error) { toast(error.message); }
    }));
    $("#tickets-list").innerHTML = tickets.length ? tickets.map(ticket => `
      <article class="ticket-card"><div><h4>${esc(ticket.event)}</h4><p class="muted tiny">${esc(ticket.category)} · ${new Date(ticket.starts_at).toLocaleString("fr-FR")}<br>${esc(ticket.venue)}<br>Statut : ${esc(ticket.status)}</p>
      ${ticket.status === "valid" ? '<span class="pill">QR prêt</span>' : ""}</div>
      <img alt="QR billet" data-qr="${esc(ticket.ticket_id)}" src="" loading="lazy"></article>`).join("") : '<p class="muted">Aucun billet payé pour le moment.</p>';
    for (const image of $("#tickets-list").querySelectorAll("img[data-qr]")) {
      try {
        const response = await fetch(`${API}/my/tickets/${image.dataset.qr}/qr.png`, {headers: {Authorization: `Token ${token}`}});
        if (!response.ok) continue;
        image.src = URL.createObjectURL(await response.blob());
      } catch {}
    }
  } catch (error) { toast(error.message); }
}
async function login(event) {
  event.preventDefault();
  try {
    const result = await api("/auth/login/", {method: "POST", body: JSON.stringify(formData(event.target))});
    token = result.token; sessionStorage.setItem("chapchap_token", token);
    setSession(result.user); event.target.reset(); toast("Connexion réussie.");
    if (["organizer", "admin"].includes(result.user.role)) loadOrganizerEvents();
  } catch (error) { toast(error.message); }
}
async function register(event) {
  event.preventDefault();
  try {
    const result = await api("/auth/register/", {method: "POST", body: JSON.stringify(formData(event.target))});
    token = result.token; sessionStorage.setItem("chapchap_token", token);
    setSession(result.user); event.target.reset(); toast("Compte client créé.");
  } catch (error) { toast(error.message); }
}
async function loadOrganizerEvents() {
  if (!currentUser || !["organizer", "admin"].includes(currentUser.role)) return;
  try {
    const events = await api("/organizer/events/");
    $("#organizer-events").innerHTML = events.length ? events.map(event => `
      <div class="stack-item"><div><strong>${esc(event.title)}</strong><small>${esc(event.status)} · ${new Date(event.starts_at).toLocaleDateString("fr-FR")}</small></div><button class="button button-light select-event" data-id="${event.id}" data-title="${esc(event.title)}">Gérer</button></div>`).join("") : '<p class="muted">Crée ton premier événement.</p>';
    $("#organizer-events").querySelectorAll(".select-event").forEach(button => button.addEventListener("click", () => selectEvent(button.dataset.id, button.dataset.title)));
  } catch (error) { toast(error.message); }
}
async function selectEvent(id, title) {
  selectedEventId = id;
  $("#selected-event-label").textContent = title;
  $("#event-management").hidden = false;
  await Promise.all([loadDashboard(), loadStaff(), loadCategories(), loadRefunds()]);
}
async function loadDashboard() {
  if (!selectedEventId) return;
  try {
    const d = await api(`/organizer/events/${selectedEventId}/dashboard/`);
    $("#dashboard").innerHTML = [
      ["Commandes", d.orders_total], ["Commandes payées", d.orders_paid],
      ["Recettes", money(d.revenue, "XAF")], ["Billets vendus", d.tickets_sold],
      ["Réservés", d.tickets_reserved], ["Disponibles", d.tickets_available],
      ["Entrées contrôlées", d.checkins], ["En attente", d.orders_pending]
    ].map(([label, value]) => `<div class="stat"><small>${esc(label)}</small><strong>${esc(value)}</strong></div>`).join("");
  } catch (error) { toast(error.message); }
}
async function loadCategories() {
  if (!selectedEventId) return;
  try {
    const event = await api(`/events/${selectedEventId}/`);
    $("#category-list").innerHTML = '<h4>Catégories</h4>' + event.ticket_categories.map(category => `
      <div class="stack-item"><div><strong>${esc(category.name)}</strong><small>${money(category.price, event.currency)} · ${category.available} disponible(s) / ${category.capacity}</small></div></div>`).join("");
  } catch (error) { toast(error.message); }
}
async function loadStaff() {
  if (!selectedEventId) return;
  try {
    const staff = await api(`/organizer/events/${selectedEventId}/staff/`);
    $("#staff-list").innerHTML = '<h4>Agents</h4>' + (staff.length ? staff.map(item => `
      <div class="stack-item"><div><strong>${esc(item.email)}</strong><small>${esc(item.role)} · ${item.is_active ? "actif" : "inactif"}</small></div><button class="button button-light remove-staff" data-id="${item.id}">Retirer</button></div>`).join("") : '<p class="muted">Aucun agent affecté.</p>');
    $("#staff-list").querySelectorAll(".remove-staff").forEach(button => button.addEventListener("click", async () => {
      try { await api(`/organizer/events/${selectedEventId}/staff/${button.dataset.id}/`, {method: "DELETE"}); loadStaff(); }
      catch (error) { toast(error.message); }
    }));
  } catch (error) { toast(error.message); }
}
async function loadRefunds() {
  if (!selectedEventId) return;
  try {
    const refunds = await api(`/organizer/events/${selectedEventId}/refunds/`);
    $("#refund-list").innerHTML = '<h4>Demandes de remboursement</h4>' + (refunds.length ? refunds.map(item => `
      <div class="stack-item"><div><strong>${esc(item.buyer_email)} · ${money(item.amount)}</strong><small>${esc(item.reason)} · ${esc(item.status)}</small></div>
      ${item.status === "requested" ? `<div><button class="button button-primary review-refund" data-id="${item.id}" data-approve="true">Approuver</button> <button class="button button-light review-refund" data-id="${item.id}" data-approve="false">Refuser</button></div>` : ""}</div>`).join("") : '<p class="muted">Aucune demande.</p>');
    $("#refund-list").querySelectorAll(".review-refund").forEach(button => button.addEventListener("click", async () => {
      try {
        await api(`/organizer/events/${selectedEventId}/refunds/`, {method: "POST", body: JSON.stringify({refund_id: Number(button.dataset.id), approve: button.dataset.approve === "true"})});
        toast("Demande examinée."); loadRefunds();
      } catch (error) { toast(error.message); }
    }));
  } catch (error) { toast(error.message); }
}
async function createEvent(event) {
  event.preventDefault();
  const data = formData(event.target);
  data.starts_at = new Date(data.starts_at).toISOString();
  data.ends_at = new Date(data.ends_at).toISOString();
  try {
    const created = await api("/organizer/events/", {method: "POST", body: JSON.stringify(data)});
    event.target.reset(); toast("Brouillon créé. Ajoute une catégorie puis publie.");
    await loadOrganizerEvents(); selectEvent(created.id, created.title);
  } catch (error) { toast(error.message); }
}
async function addCategory(event) {
  event.preventDefault();
  if (!selectedEventId) return;
  const data = formData(event.target);
  data.price = Number(data.price); data.capacity = Number(data.capacity);
  try {
    await api(`/organizer/events/${selectedEventId}/categories/`, {method: "POST", body: JSON.stringify(data)});
    event.target.reset(); toast("Catégorie ajoutée."); loadCategories();
  } catch (error) { toast(error.message); }
}
async function addStaff(event) {
  event.preventDefault();
  if (!selectedEventId) return;
  try {
    await api(`/organizer/events/${selectedEventId}/staff/`, {method: "POST", body: JSON.stringify(formData(event.target))});
    event.target.reset(); toast("Agent affecté."); loadStaff();
  } catch (error) { toast(error.message); }
}
async function publishEvent() {
  if (!selectedEventId) return;
  try {
    await api(`/organizer/events/${selectedEventId}/publish/`, {method: "POST"});
    toast("Événement publié."); loadOrganizerEvents(); loadCategories();
  } catch (error) { toast(error.message); }
}
async function scan(event) {
  event.preventDefault();
  const payload = formData(event.target).qr_payload;
  const scanEventId = $("#scan-event").value;
  if (!scanEventId) { toast("Aucun événement assigné pour le contrôle."); return; }
  try {
    const result = await api(`/organizer/events/${scanEventId}/check-in/`, {method: "POST", body: JSON.stringify({qr_payload: payload})});
    $("#scan-result").textContent = `Entrée acceptée · ${result.event} · ${new Date(result.checked_in_at).toLocaleTimeString("fr-FR")}`;
    $("#scan-result").className = "success";
    event.target.reset();
  } catch (error) {
    $("#scan-result").textContent = error.message;
    $("#scan-result").className = "error";
  }
}

async function loadMyEvents() {
  try {
    const events = await api("/my/events/");
    $("#scan-event").innerHTML = events.length
      ? '<option value="">Choisir un événement…</option>' + events.map(item => '<option value="' + item.id + '">' + esc(item.title) + ' · ' + esc(item.role) + '</option>').join("")
      : '<option value="">Aucun événement assigné</option>';
  } catch (error) {
    $("#scan-event").innerHTML = '<option value="">Impossible de charger les événements</option>';
  }
}
$("#login-form").addEventListener("submit", login);
$("#register-form").addEventListener("submit", register);
$("#event-form").addEventListener("submit", createEvent);
$("#category-form").addEventListener("submit", addCategory);
$("#staff-form").addEventListener("submit", addStaff);
$("#scan-form").addEventListener("submit", scan);
$("#publish-event").addEventListener("click", publishEvent);
$("#load-dashboard").addEventListener("click", () => { loadDashboard(); loadCategories(); loadStaff(); loadRefunds(); });
$("#refresh-events").addEventListener("click", loadEvents);
$("#logout-button").addEventListener("click", async () => {
  try { await api("/auth/logout/", {method: "POST"}); } catch {}
  token = null; sessionStorage.removeItem("chapchap_token"); setSession(null); toast("Déconnexion effectuée.");
});
loadEvents();
loadSession();


let scanStream = null;
let cameraActive = false;

async function stopCamera() {
  cameraActive = false;
  if (scanStream) scanStream.getTracks().forEach(track => track.stop());
  scanStream = null;
  $("#scan-video").srcObject = null;
  $("#scan-video").hidden = true;
  $("#camera-button").textContent = "Scanner avec la caméra";
}

async function startCamera() {
  if (!("BarcodeDetector" in window)) {
    toast("Ce navigateur ne prend pas en charge le scan QR natif. Utilise la saisie manuelle.");
    return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    toast("La caméra nécessite un navigateur sécurisé (HTTPS).");
    return;
  }
  try {
    const detector = new BarcodeDetector({formats: ["qr_code"]});
    scanStream = await navigator.mediaDevices.getUserMedia({
      video: {facingMode: {ideal: "environment"}}
    });
    const video = $("#scan-video");
    video.srcObject = scanStream;
    video.hidden = false;
    await video.play();
    cameraActive = true;
    $("#camera-button").textContent = "Arrêter la caméra";
    const detectFrame = async () => {
      if (!cameraActive) return;
      try {
        const codes = await detector.detect(video);
        if (codes.length && codes[0].rawValue) {
          $("#scan-form").elements.qr_payload.value = codes[0].rawValue;
          await stopCamera();
          $("#scan-form").requestSubmit();
          return;
        }
      } catch {}
      if (cameraActive) requestAnimationFrame(detectFrame);
    };
    requestAnimationFrame(detectFrame);
  } catch (error) {
    await stopCamera();
    toast("Impossible d’ouvrir la caméra : " + error.message);
  }
}

$("#camera-button").addEventListener("click", () => {
  if (cameraActive) stopCamera();
  else startCamera();
});
