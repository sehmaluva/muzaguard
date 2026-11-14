import React from "react";

interface StatusBadgeProps {
  type: "risk" | "source" | "media" | "alert";
  value: string | null | undefined;
  size?: "sm" | "md";
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ type, value, size = "md" }) => {
  if (!value) return <span className="badge badge-muted">Unknown</span>;

  const normalized = value.toLowerCase();
  const sz = size === "sm" ? "badge-sm" : "";

  if (type === "risk") {
    if (normalized === "emergency" || normalized === "high") {
      return <span className={`badge badge-risk-high ${sz}`}>{normalized === "emergency" ? "Emergency" : "High Risk"}</span>;
    }
    if (normalized === "warning" || normalized === "moderate") {
      return <span className={`badge badge-risk-moderate ${sz}`}>{normalized === "warning" ? "Warning" : "Moderate"}</span>;
    }
    if (normalized === "watch") {
      return <span className={`badge badge-risk-moderate ${sz}`}>Watch</span>;
    }
    if (normalized === "emergency") {
      return <span className={`badge badge-risk-high ${sz}`}>Emergency</span>;
    }
    if (normalized === "warning") {
      return <span className={`badge badge-risk-high ${sz}`}>Warning</span>;
    }
    if (normalized === "watch" || normalized === "moderate") {
      return <span className={`badge badge-risk-moderate ${sz}`}>{normalized === "watch" ? "Watch" : "Moderate"}</span>;
    }
    if (normalized === "low" || normalized === "normal") {
      return <span className={`badge badge-risk-low ${sz}`}>{normalized === "normal" ? "Normal" : "Low Risk"}</span>;
    }
    return <span className={`badge badge-muted ${sz}`}>{value}</span>;
  }

  if (type === "source") {
    if (normalized === "whatsapp") {
      return <span className={`badge badge-whatsapp ${sz}`}>WhatsApp</span>;
    }
    if (normalized === "ussd") {
      return <span className={`badge badge-ussd ${sz}`}>USSD (*384#)</span>;
    }
    if (normalized === "focal_person") {
      return <span className={`badge badge-focal ${sz}`}>IKS provider</span>;
    }
    return <span className={`badge badge-muted ${sz}`}>{value}</span>;
  }

  if (type === "media") {
    if (normalized === "image") {
      return <span className={`badge badge-media-image ${sz}`}>Photo</span>;
    }
    if (normalized === "audio") {
      return <span className={`badge badge-media-audio ${sz}`}>Voice Note</span>;
    }
    return null;
  }

  if (type === "alert") {
    if (normalized === "pending") {
      return <span className={`badge badge-alert-pending ${sz}`}>Pending Approval</span>;
    }
    if (normalized === "sent") {
      return <span className={`badge badge-alert-sent ${sz}`}>Dispatched</span>;
    }
    if (normalized === "acknowledged") {
      return <span className={`badge badge-alert-ack ${sz}`}>Acknowledged</span>;
    }
    if (normalized === "rejected") {
      return <span className={`badge badge-alert-rejected ${sz}`}>Rejected</span>;
    }
    if (normalized === "failed") {
      return <span className={`badge badge-alert-failed ${sz}`}>Failed</span>;
    }
    return <span className={`badge badge-muted ${sz}`}>{value}</span>;
  }

  return <span className={`badge badge-muted ${sz}`}>{value}</span>;
};
