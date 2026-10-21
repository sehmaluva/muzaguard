import React from "react";

export const RiverFlowBackground: React.FC = () => {
  return (
    <div className="river-flow-backdrop" aria-hidden="true">
      {/* Soft ambient water/lime radiance orbs */}
      <div className="river-ambient-orb orb-lime" />
      <div className="river-ambient-orb orb-milky" />
      <div className="river-ambient-orb orb-emerald" />

      {/* Meandering River Basin SVG */}
      <svg
        className="river-svg-canvas"
        viewBox="0 0 1440 900"
        preserveAspectRatio="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <defs>
          <linearGradient id="riverChannelGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#84cc16" stopOpacity="0.08" />
            <stop offset="45%" stopColor="#22c55e" stopOpacity="0.07" />
            <stop offset="85%" stopColor="#ffffff" stopOpacity="0.12" />
            <stop offset="100%" stopColor="#84cc16" stopOpacity="0.06" />
          </linearGradient>

          <linearGradient id="streamMilkyGrad" x1="0%" y1="0%" x2="100%" y2="50%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.5" />
            <stop offset="50%" stopColor="#fcfbf7" stopOpacity="0.65" />
            <stop offset="100%" stopColor="#84cc16" stopOpacity="0.4" />
          </linearGradient>

          <linearGradient id="streamLimeGrad" x1="100%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#84cc16" stopOpacity="0.45" />
            <stop offset="60%" stopColor="#a3e635" stopOpacity="0.3" />
            <stop offset="100%" stopColor="#ffffff" stopOpacity="0.25" />
          </linearGradient>
        </defs>

        {/* Primary River Channel Bed */}
        <path
          className="river-bed-wide"
          d="M-80,120 C220,180 340,40 620,160 C900,280 1020,120 1520,240 L1520,380 C1080,260 920,410 640,290 C360,170 180,330 -80,260 Z"
          fill="url(#riverChannelGrad)"
        />

        {/* Secondary River Meander */}
        <path
          className="river-bed-meander"
          d="M-40,680 C260,560 480,740 780,620 C1080,500 1260,660 1540,580 L1540,690 C1220,770 1020,620 740,730 C460,840 220,670 -40,790 Z"
          fill="url(#riverChannelGrad)"
        />

        {/* Dynamic Water Current Streamlines (Animated with dash offset & gentle wave) */}
        <path
          className="river-current-line line-main"
          d="M-60,180 C240,240 360,90 630,210 C900,330 1040,180 1500,290"
          fill="none"
          stroke="url(#streamMilkyGrad)"
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeDasharray="24 16"
        />

        <path
          className="river-current-line line-subtle"
          d="M-60,215 C230,270 380,130 650,245 C920,360 1060,215 1500,320"
          fill="none"
          stroke="url(#streamLimeGrad)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeDasharray="18 14"
        />

        <path
          className="river-current-line line-foam"
          d="M-60,150 C210,210 330,60 600,180 C870,300 1010,150 1500,260"
          fill="none"
          stroke="#ffffff"
          strokeWidth="1.5"
          strokeOpacity="0.45"
          strokeLinecap="round"
          strokeDasharray="12 20"
        />

        {/* Southern Tributary Current */}
        <path
          className="river-current-line line-tributary"
          d="M-40,720 C260,600 490,780 790,660 C1090,540 1280,700 1520,620"
          fill="none"
          stroke="url(#streamMilkyGrad)"
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray="22 18"
        />

        <path
          className="river-current-line line-tributary-lime"
          d="M-40,750 C240,630 460,810 760,695 C1060,580 1250,735 1520,655"
          fill="none"
          stroke="url(#streamLimeGrad)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeDasharray="16 16"
        />

        {/* Hydrological Topographic Contour Ripples */}
        <g className="topo-contours" stroke="#84cc16" strokeOpacity="0.12" fill="none" strokeWidth="1">
          <ellipse cx="620" cy="210" rx="140" ry="45" />
          <ellipse cx="620" cy="210" rx="190" ry="60" strokeDasharray="6 8" />
          <ellipse cx="1060" cy="620" rx="160" ry="50" />
          <ellipse cx="1060" cy="620" rx="220" ry="70" strokeDasharray="8 10" />
        </g>
      </svg>
    </div>
  );
};
