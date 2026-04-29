let map, directionsService, directionsRenderer, autocompleteOrigin, autocompleteDest;

function getQueryParam(key) {
    return new URLSearchParams(window.location.search).get(key) || '';
}

function calculateRoute(origin, destination) {
    if (!origin || !destination) {
        alert('Please enter both origin and destination.');
        return;
    }

    directionsService.route(
        {
            origin: origin,
            destination: destination,
            travelMode: google.maps.TravelMode.WALKING,
            unitSystem: google.maps.UnitSystem.METRIC,
            avoidHighways: true,
            avoidTolls: true,
        },
        (result, status) => {
            if (status === 'OK') {
                directionsRenderer.setDirections(result);
            } else {
                console.error('Directions failed:', status);
                alert(`Route not found: ${status}. Try nearby campus landmarks.`);
            }
        }
    );
}

// 🎓 Define your university's bounding box & center
const CAMPUS_BOUNDS = {
    north: 0.2964, // Top lat
    south: 0.2884, // Bottom lat
    east: 34.7662, // Right lng
    west: 34.7582, // Left lng
};
const CAMPUS_CENTER = { lat: 0.2924, lng: 34.7622 };

// 📍 Key campus locations (customize these)
const CAMPUS_POIS = [
   { name: "Main Gate", lat: 0.2918, lng: 34.7615, icon: "🚪" },
    { name: "Administration Block", lat: 0.2926, lng: 34.7620, icon: "🏛️" },
    { name: "Central Library", lat: 0.2930, lng: 34.7628, icon: "📚" },
    { name: "School of Computing", lat: 0.2922, lng: 34.7635, icon: "💻" },
    { name: "Student Hostels (Block A)", lat: 0.2900, lng: 34.7610, icon: "🛏️" },
    { name: "Cafeteria", lat: 0.2928, lng: 34.7618, icon: "🍽️" },
    { name: "Sports Ground", lat: 0.2890, lng: 34.7640, icon: "⚽" },
    { name: "Health Centre", lat: 0.2935, lng: 34.7610, icon: "🏥" }
];

function initMap() {
    map = new google.maps.Map(document.getElementById("map"), {
        center: CAMPUS_CENTER,
        zoom: 17,
        restriction: {
            latLngBounds: CAMPUS_BOUNDS,
            strictBounds: true,
        },
        mapTypeControl: false,
        fullscreenControl: false,
        streetViewControl: false,
    });

    // Add POI markers
    CAMPUS_POIS.forEach(poi => {
        new google.maps.Marker({
            position: { lat: poi.lat, lng: poi.lng },
            map: map,
            title: poi.name,
            icon: { path: google.maps.SymbolPath.CIRCLE, scale: 8, fillColor: "#4285F4", fillOpacity: 1, strokeWeight: 0 },
        });
    });

    directionsService = new google.maps.DirectionsService();
    directionsRenderer = new google.maps.DirectionsRenderer({
        map: map,
        panel: document.getElementById("directions-panel"),
        draggable: true,
        polylineOptions: { strokeColor: "#4285F4", strokeWeight: 5 },
    });

    // 🔍 Autocomplete restricted to campus bounds
    const autocompleteOptions = { bounds: CAMPUS_BOUNDS, strictBounds: true };
    autocompleteOrigin = new google.maps.places.Autocomplete(document.getElementById("origin"), autocompleteOptions);
    autocompleteDest = new google.maps.places.Autocomplete(document.getElementById("destination"), autocompleteOptions);

    const originParam = getQueryParam('origin');
    const destinationParam = getQueryParam('destination');

    if (originParam) {
        document.getElementById('origin').value = originParam;
    }
    if (destinationParam) {
        document.getElementById('destination').value = destinationParam;
    }

    if (originParam && destinationParam) {
        calculateRoute(originParam, destinationParam);
    }
}

document.getElementById("get-directions").addEventListener("click", () => {
    const origin = document.getElementById("origin").value.trim();
    const destination = document.getElementById("destination").value.trim();

    if (!origin || !destination) {
        alert("Please enter both origin and destination.");
        return;
    }

    calculateRoute(origin, destination);
});

window.initMap = initMap;