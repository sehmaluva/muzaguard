import React from "react";

export const OrbitingEarthBackground: React.FC = () => {
  return (
    <div className="orbiting-earth-backdrop" aria-hidden="true">
      {/* Ambient background radiance */}
      <div className="earth-glow-underlay" />

      {/* Orbit System Stage */}
      <div className="orbit-system-wrap">
        {/* The Earth Globe */}
        <div className="earth-globe">
          <div className="earth-atmosphere" />
          <svg
            className="earth-svg"
            viewBox="0 0 200 200"
            xmlns="http://www.w3.org/2000/svg"
          >
            <defs>
              <radialGradient id="globeGrad" cx="35%" cy="30%" r="70%">
                <stop offset="0%" stopColor="#7dd3fc" />
                <stop offset="45%" stopColor="#0284c7" />
                <stop offset="75%" stopColor="#075985" />
                <stop offset="100%" stopColor="#0c4a6e" />
              </radialGradient>
              <linearGradient id="cloudGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="#ffffff" stopOpacity="0.92" />
                <stop offset="60%" stopColor="#f7f9fc" stopOpacity="0.55" />
                <stop offset="100%" stopColor="#bae6fd" stopOpacity="0.25" />
              </linearGradient>
            </defs>

            {/* Base Sphere */}
            <circle cx="100" cy="100" r="88" fill="url(#globeGrad)" />

            {/* Latitude and Longitude Grids (Simulating Earth Geodesics) */}
            <g className="earth-grid" stroke="#e0f2fe" strokeOpacity="0.45" fill="none" strokeWidth="1">
              <ellipse cx="100" cy="100" rx="88" ry="28" />
              <ellipse cx="100" cy="100" rx="88" ry="56" />
              <ellipse cx="100" cy="100" rx="28" ry="88" />
              <ellipse cx="100" cy="100" rx="58" ry="88" />
              <line x1="12" y1="100" x2="188" y2="100" />
              <line x1="100" y1="12" x2="100" y2="188" />
            </g>

            {/* Stylized Floating Cloud / Continent Swirls */}
            <g className="earth-continents" fill="url(#cloudGrad)">
              <path d="M70,60 Q85,45 105,52 Q125,58 115,75 Q98,90 82,78 Z" />
              <path d="M110,95 Q135,80 150,105 Q140,128 118,120 Q100,115 110,95 Z" />
              <path d="M50,110 Q70,95 80,120 Q70,145 52,135 Q40,125 50,110 Z" />
            </g>

            {/* Southern Africa / Zambezi Basin Focus Pin Indicator */}
            <circle cx="112" cy="116" r="4" fill="#ffffff" />
            <circle cx="112" cy="116" r="8" fill="none" stroke="#ffffff" strokeWidth="1.2" className="beacon-ping" />
          </svg>
        </div>

        {/* Inclined Orbital Track */}
        <div className="orbit-track-ring">
          {/* Orbiting Telemetry Satellite */}
          <div className="orbiting-satellite">
            <div className="satellite-body" />
            <div className="satellite-solar-l" />
            <div className="satellite-solar-r" />
            <div className="satellite-beacon" />
          </div>
        </div>

        {/* Secondary Polar Orbit Track */}
        <div className="polar-track-ring" />
      </div>

      {/* Milky Atmospheric Particles */}
      <div className="cosmic-particles">
        <span className="particle p1" />
        <span className="particle p2" />
        <span className="particle p3" />
        <span className="particle p4" />
        <span className="particle p5" />
      </div>
    </div>
  );
};
