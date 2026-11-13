import React from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Cpu,
  LogOut,
  MapPin,
  PanelLeftClose,
  PanelLeftOpen,
  Radio,
  Users,
  Waves,
  X,
} from "lucide-react";
import { NavScreen, SessionUser } from "../types";

interface SidebarProps {
  currentScreen: NavScreen;
  onNavigate: (screen: NavScreen) => void;
  user: SessionUser;
  pendingAlertsCount: number;
  unreadIksCount: number;
  onLogout: () => void;
  open?: boolean;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  onClose?: () => void;
  showDirectory?: boolean;
}

export const Sidebar: React.FC<SidebarProps> = ({
  currentScreen,
  onNavigate,
  user,
  pendingAlertsCount,
  unreadIksCount,
  onLogout,
  open = false,
  collapsed = false,
  onToggleCollapse,
  onClose,
  showDirectory = false,
}) => {
  const roleFormat = (role: string) => {
    return role.replace(/_/g, " ").toUpperCase();
  };

  const username = user?.username || "User";
  const displayRole = user?.role ? roleFormat(user.role) : "OPERATOR";

  return (
    <aside className={`eoc-sidebar ${open ? "is-open" : ""}`} id="app-sidebar">
      <div className="eoc-brand">
        <img
          src="/favicon.svg"
          alt=""
          width={38}
          height={38}
          className="brand-mark"
        />
        <div className="eoc-brand-text">
          <span className="eoc-title">MuzaGuard</span>
          <span className="eoc-subtitle">Muzarabani District</span>
        </div>
        <button
          type="button"
          className="nav-collapse-btn"
          onClick={onToggleCollapse}
          aria-expanded={!collapsed}
          aria-controls="app-sidebar"
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
        >
          {collapsed ? (
            <PanelLeftOpen size={18} />
          ) : (
            <PanelLeftClose size={18} />
          )}
        </button>
        <button
          type="button"
          className="sidebar-close"
          onClick={onClose}
          aria-label="Close menu"
        >
          <X size={18} />
        </button>
      </div>

      <div className="eoc-nav-section-label">OPERATIONS & SENSORS</div>

      <nav className="eoc-nav">
        <button
          type="button"
          className={`eoc-nav-item ${currentScreen === "situation" ? "active" : ""}`}
          onClick={() => onNavigate("situation")}
          aria-current={currentScreen === "situation" ? "page" : undefined}
        >
          <Activity size={18} className="nav-icon" />
          <span className="nav-label">Situation Overview</span>
        </button>

        <button
          type="button"
          className={`eoc-nav-item ${currentScreen === "hydrology" ? "active" : ""}`}
          onClick={() => onNavigate("hydrology")}
          aria-current={currentScreen === "hydrology" ? "page" : undefined}
        >
          <Waves size={18} className="nav-icon" />
          <span className="nav-label">Water Level & Graphs</span>
        </button>

        <button
          type="button"
          className={`eoc-nav-item ${currentScreen === "nodes" ? "active" : ""}`}
          onClick={() => onNavigate("nodes")}
          aria-current={currentScreen === "nodes" ? "page" : undefined}
        >
          <MapPin size={18} className="nav-icon" />
          <span className="nav-label">Monitoring Nodes</span>
        </button>

        <button
          type="button"
          className={`eoc-nav-item ${currentScreen === "forecast" ? "active" : ""}`}
          onClick={() => onNavigate("forecast")}
          aria-current={currentScreen === "forecast" ? "page" : undefined}
        >
          <Cpu size={18} className="nav-icon" />
          <span className="nav-label">Risk Decision</span>
        </button>

        <div className="eoc-nav-section-label" style={{ marginTop: "14px" }}>
          COMMUNITY & WARNINGS
        </div>

        <button
          type="button"
          className={`eoc-nav-item ${currentScreen === "iks" ? "active" : ""}`}
          onClick={() => onNavigate("iks")}
          aria-current={currentScreen === "iks" ? "page" : undefined}
        >
          <BookOpen size={18} className="nav-icon" />
          <span className="nav-label">Indigenous Knowledge (IKS)</span>
          {unreadIksCount > 0 ? (
            <span
              className="nav-counter alert-counter"
              title={`${unreadIksCount} unread community reports`}
            >
              {unreadIksCount}
            </span>
          ) : null}
        </button>

        <button
          type="button"
          className={`eoc-nav-item ${currentScreen === "alerts" ? "active" : ""}`}
          onClick={() => onNavigate("alerts")}
          aria-current={currentScreen === "alerts" ? "page" : undefined}
        >
          <AlertTriangle size={18} className="nav-icon" />
          <span className="nav-label">Early Warnings & SMS</span>
          {pendingAlertsCount > 0 ? (
            <span
              className="nav-counter alert-counter"
              title={`${pendingAlertsCount} pending approvals`}
            >
              {pendingAlertsCount}
            </span>
          ) : null}
        </button>

        {showDirectory ? (
          <button
            type="button"
            className={`eoc-nav-item ${currentScreen === "community" ? "active" : ""}`}
            onClick={() => onNavigate("community")}
            aria-current={currentScreen === "community" ? "page" : undefined}
          >
            <Users size={18} className="nav-icon" />
            <span className="nav-label">Community & Users</span>
          </button>
        ) : null}

        <div className="eoc-nav-section-label" style={{ marginTop: "14px" }}>
          INTEGRATION
        </div>

        <button
          type="button"
          className={`eoc-nav-item ${currentScreen === "channels" ? "active" : ""}`}
          onClick={() => onNavigate("channels")}
          aria-current={currentScreen === "channels" ? "page" : undefined}
        >
          <Radio size={18} className="nav-icon" />
          <span className="nav-label">Gateways & Backend</span>
        </button>
      </nav>

      <div className="eoc-sidebar-footer">
        <div className="eoc-user-badge">
          <div className="eoc-user-avatar">
            {username.slice(0, 1).toUpperCase()}
          </div>
          <div className="eoc-user-info">
            <span className="eoc-username">{username}</span>
            <span className="eoc-role">{displayRole}</span>
          </div>
        </div>
        <button
          type="button"
          className="eoc-signout-btn"
          onClick={onLogout}
          title="Sign out of EOC"
        >
          <LogOut size={16} />
          <span>Sign Out</span>
        </button>
      </div>
    </aside>
  );
};
