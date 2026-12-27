/**
 * CivicSignal AI - Google Maps JavaScript API integration + safe fallback.
 * Note: Only the browser-restricted GOOGLE_MAPS_API_KEY is used here.
 * GEMINI_API_KEY is never exposed to frontend JavaScript.
 */

window.initCivicPickerMap = function () {
  const mapEl = document.getElementById("pickerMap");
  if (!mapEl || typeof google === "undefined" || !google.maps) return;

  const latInput = document.getElementById("latitude");
  const lngInput = document.getElementById("longitude");
  const locInput = document.getElementById("location_text");

  const defaultLat = parseFloat(mapEl.dataset.defaultLat || "28.6139");
  const defaultLng = parseFloat(mapEl.dataset.defaultLng || "77.2090");
  const defaultZoom = parseInt(mapEl.dataset.defaultZoom || "12", 10);

  const initialLat = latInput && latInput.value ? parseFloat(latInput.value) : defaultLat;
  const initialLng = lngInput && lngInput.value ? parseFloat(lngInput.value) : defaultLng;

  const map = new google.maps.Map(mapEl, {
    center: { lat: initialLat, lng: initialLng },
    zoom: defaultZoom,
    mapTypeControl: false,
    streetViewControl: false,
  });

  let marker = null;
  const geocoder = new google.maps.Geocoder();

  function setPin(lat, lng, shouldReverseGeocode) {
    const pos = { lat: Number(lat), lng: Number(lng) };
    if (!marker) {
      marker = new google.maps.Marker({
        position: pos,
        map: map,
        draggable: true,
        title: "Reported issue location",
      });
      marker.addListener("dragend", (ev) => {
        setPin(ev.latLng.lat(), ev.latLng.lng(), true);
      });
    } else {
      marker.setPosition(pos);
    }
    if (latInput) latInput.value = pos.lat.toFixed(6);
    if (lngInput) lngInput.value = pos.lng.toFixed(6);

    const statusEl = document.getElementById("gpsStatus");
    if (statusEl) {
      statusEl.textContent = `Pinned: ${pos.lat.toFixed(5)}, ${pos.lng.toFixed(5)}`;
    }

    if (shouldReverseGeocode && locInput) {
      geocoder.geocode({ location: pos }, (results, status) => {
        if (status === "OK" && results && results[0]) {
          locInput.value = results[0].formatted_address;
        }
      });
    }
  }

  if (latInput && lngInput && latInput.value && lngInput.value) {
    setPin(initialLat, initialLng, false);
  }

  map.addListener("click", (ev) => {
    setPin(ev.latLng.lat(), ev.latLng.lng(), true);
  });

  window.__civicMapSetPin = (lat, lng) => {
    map.panTo({ lat, lng });
    map.setZoom(16);
    setPin(lat, lng, true);
  };
};

// Browser GPS detection works whether or not Google Maps API key is configured
document.addEventListener("DOMContentLoaded", () => {
  const gpsBtn = document.getElementById("btnUseGps");
  const statusEl = document.getElementById("gpsStatus");
  const latInput = document.getElementById("latitude");
  const lngInput = document.getElementById("longitude");
  const locInput = document.getElementById("location_text");

  if (gpsBtn) {
    gpsBtn.addEventListener("click", () => {
      if (!navigator.geolocation) {
        if (statusEl) statusEl.textContent = "Geolocation is not supported by your browser. Please enter location manually.";
        return;
      }
      if (statusEl) statusEl.textContent = "Requesting GPS permission...";
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const lat = pos.coords.latitude;
          const lng = pos.coords.longitude;
          if (latInput) latInput.value = lat.toFixed(6);
          if (lngInput) lngInput.value = lng.toFixed(6);
          if (locInput && !locInput.value.trim()) {
            locInput.value = `GPS Pin (${lat.toFixed(5)}, ${lng.toFixed(5)})`;
          }
          if (statusEl) {
            statusEl.textContent = `GPS captured: ${lat.toFixed(5)}, ${lng.toFixed(5)}`;
          }
          if (typeof window.__civicMapSetPin === "function") {
            window.__civicMapSetPin(lat, lng);
          }
        },
        (err) => {
          if (statusEl) {
            if (err.code === err.PERMISSION_DENIED) {
              statusEl.textContent = "GPS permission denied. No problem—please enter your location manually.";
            } else {
              statusEl.textContent = "Could not detect GPS location. Please enter it manually.";
            }
          }
        },
        { enableHighAccuracy: true, timeout: 10000 }
      );
    });
  }
});

/**
 * Admin overview / map view marker renderer using Google Maps JavaScript API.
 */
window.initCivicAdminMap = function () {
  const mapEl = document.getElementById("adminMap");
  if (!mapEl || typeof google === "undefined" || !google.maps) return;

  const dataScript = document.getElementById("mapComplaintsData");
  const complaints = dataScript ? JSON.parse(dataScript.textContent || "[]") : [];
  const defaultLat = parseFloat(mapEl.dataset.defaultLat || "28.6139");
  const defaultLng = parseFloat(mapEl.dataset.defaultLng || "77.2090");
  const defaultZoom = parseInt(mapEl.dataset.defaultZoom || "12", 10);

  const map = new google.maps.Map(mapEl, {
    center: { lat: defaultLat, lng: defaultLng },
    zoom: defaultZoom,
    mapTypeControl: true,
    streetViewControl: false,
  });

  const infoWindow = new google.maps.InfoWindow();
  const bounds = new google.maps.LatLngBounds();

  const colorMap = {
    Critical: "#dc2626",
    High: "#ea580c",
    Medium: "#d97706",
    Low: "#059669",
  };

  complaints.forEach((c) => {
    if (c.latitude === null || c.longitude === null) return;
    const pos = { lat: Number(c.latitude), lng: Number(c.longitude) };
    const color = colorMap[c.priority] || "#0891b2";

    const marker = new google.maps.Marker({
      position: pos,
      map: map,
      title: `${c.code}: ${c.title}`,
      icon: {
        path: google.maps.SymbolPath.CIRCLE,
        scale: 9,
        fillColor: color,
        fillOpacity: 0.9,
        strokeColor: "#ffffff",
        strokeWeight: 2,
      },
    });

    marker.addListener("click", () => {
      const safeTitle = String(c.title).replace(/</g, "&lt;").replace(/>/g, "&gt;");
      const safeLoc = String(c.location).replace(/</g, "&lt;").replace(/>/g, "&gt;");
      infoWindow.setContent(`
        <div style="min-width:220px;font-family:Inter,sans-serif;">
          <div style="font-size:11px;font-weight:700;color:#0891b2;">${c.code}</div>
          <div style="font-weight:700;margin:2px 0;color:#0f2b4c;">${safeTitle}</div>
          <div style="font-size:12px;color:#475569;margin-bottom:4px;">${safeLoc}</div>
          <div style="font-size:12px;"><strong>Priority:</strong> ${c.priority} &middot; <strong>Status:</strong> ${c.status}</div>
          <div style="font-size:12px;margin-bottom:6px;"><strong>Dept:</strong> ${c.department}</div>
          <a href="/admin/complaints/${c.id}" style="font-size:12px;font-weight:600;color:#0891b2;">Open Admin Review &rarr;</a>
        </div>
      `);
      infoWindow.open(map, marker);
    });

    bounds.extend(pos);
  });

  if (complaints.length > 0) {
    map.fitBounds(bounds);
  }
};

/**
 * Single complaint detail pin map.
 */
window.initCivicDetailMap = function () {
  const mapEl = document.getElementById("detailMap");
  if (!mapEl || typeof google === "undefined" || !google.maps) return;
  const lat = parseFloat(mapEl.dataset.lat);
  const lng = parseFloat(mapEl.dataset.lng);
  if (Number.isNaN(lat) || Number.isNaN(lng)) return;

  const pos = { lat, lng };
  const map = new google.maps.Map(mapEl, { center: pos, zoom: 15, streetViewControl: false });
  new google.maps.Marker({ position: pos, map, title: mapEl.dataset.title || "Complaint Location" });
};
