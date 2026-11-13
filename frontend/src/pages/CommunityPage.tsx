import React, { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  Edit2,
  Filter,
  MessageSquare,
  Phone,
  PlusCircle,
  Radio,
  RefreshCw,
  Search,
  Shield,
  Smartphone,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { AlertRecipientRecord, SessionUser } from "../types";
import { api } from "../services/api";
import { Pagination } from "../components/Pagination";

interface CommunityPageProps {
  token: string | null;
  currentUser: SessionUser;
  canManage: boolean;
  onRefreshAll?: () => Promise<void>;
}

function wardLabel(key?: string): string {
  if (key === "ward_1") return "Chadereka Ward 1";
  if (key === "other") return "Other";
  return "—";
}

function communityRoleLabel(key?: string): string {
  if (key === "community_member" || key === "resident") return "Resident";
  if (key === "ngo_partner") return "NGO partner";
  if (key === "village_head") return "Village headman";
  if (key === "ward_coordinator") return "Chief";
  if (key === "iks_provider") return "IKS provider";
  return "—";
}

function registrationLabel(status?: string): string {
  return status === "in_progress" ? "In progress" : "Complete";
}

export const CommunityPage: React.FC<CommunityPageProps> = ({
  token,
  currentUser,
  canManage,
  onRefreshAll,
}) => {
  const [activeTab, setActiveTab] = useState<"subscribers" | "register" | "staff">("subscribers");
  const [recipients, setRecipients] = useState<AlertRecipientRecord[]>([]);
  const [staffUsers, setStaffUsers] = useState<SessionUser[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Filter States
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [debouncedSearch, setDebouncedSearch] = useState<string>("");
  const [roleFilter, setRoleFilter] = useState<string>("all");
  const [channelFilter, setChannelFilter] = useState<string>("all");
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [wardFilter, setWardFilter] = useState<string>("all");
  const [registrationFilter, setRegistrationFilter] = useState<string>("all");

  // Pagination State for Subscribers
  const [recipientPage, setRecipientPage] = useState<number>(1);
  const [recipientPageSize, setRecipientPageSize] = useState<number>(25);

  // Pagination State for Staff Users
  const [staffPage, setStaffPage] = useState<number>(1);
  const [staffPageSize, setStaffPageSize] = useState<number>(10);

  // Registration Form State
  const [formName, setFormName] = useState<string>("");
  const [formPhone, setFormPhone] = useState<string>("+263");
  const [formRole, setFormRole] = useState<string>("community");
  const [formChannel, setFormChannel] = useState<string>("sms");
  const [formLanguage, setFormLanguage] = useState<string>("en");
  const [formVillage, setFormVillage] = useState<string>("");
  const [formWard, setFormWard] = useState<string>("ward_1");
  const [formCommunityRole, setFormCommunityRole] = useState<string>("community_member");
  const [formSubmitting, setFormSubmitting] = useState<boolean>(false);
  const [formFeedback, setFormFeedback] = useState<{ text: string; type: "success" | "error" } | null>(null);

  // Edit Modal State
  const [editingItem, setEditingItem] = useState<AlertRecipientRecord | null>(null);
  const [editName, setEditName] = useState<string>("");
  const [newPhone, setNewPhone] = useState<string>("");
  const [editRole, setEditRole] = useState<string>("community");
  const [editChannel, setEditChannel] = useState<string>("sms");
  const [editLanguage, setEditLanguage] = useState<string>("en");
  const [editVillage, setEditVillage] = useState<string>("");
  const [editWard, setEditWard] = useState<string>("");
  const [editCommunityRole, setEditCommunityRole] = useState<string>("");
  const [editRegistrationStatus, setEditRegistrationStatus] = useState<string>("complete");
  const [editIsActive, setEditIsActive] = useState<boolean>(true);
  const [editSaving, setEditSaving] = useState<boolean>(false);
  const [editError, setEditError] = useState<string | null>(null);

  // Staff User Edit & Create State
  const [editingStaff, setEditingStaff] = useState<SessionUser | null>(null);
  const [editStaffUsername, setEditStaffUsername] = useState<string>("");
  const [editStaffEmail, setEditStaffEmail] = useState<string>("");
  const [editStaffFirstName, setEditStaffFirstName] = useState<string>("");
  const [editStaffLastName, setEditStaffLastName] = useState<string>("");
  const [editStaffRole, setEditStaffRole] = useState<"admin" | "rescue_coordinator" | "viewer">("viewer");
  const [editStaffIsActive, setEditStaffIsActive] = useState<boolean>(true);
  const [editStaffPassword, setEditStaffPassword] = useState<string>("");
  const [editStaffSaving, setEditStaffSaving] = useState<boolean>(false);
  const [editStaffError, setEditStaffError] = useState<string | null>(null);

  const [showAddStaffModal, setShowAddStaffModal] = useState<boolean>(false);
  const [newStaffUsername, setNewStaffUsername] = useState<string>("");
  const [newStaffEmail, setNewStaffEmail] = useState<string>("");
  const [newStaffFirstName, setNewStaffFirstName] = useState<string>("");
  const [newStaffLastName, setNewStaffLastName] = useState<string>("");
  const [newStaffRole, setNewStaffRole] = useState<"admin" | "rescue_coordinator" | "viewer">("rescue_coordinator");
  const [newStaffPassword, setNewStaffPassword] = useState<string>("");
  const [newStaffSubmitting, setNewStaffSubmitting] = useState<boolean>(false);
  const [newStaffError, setNewStaffError] = useState<string | null>(null);

  const fetchData = useCallback(async () => {
    setError(null);
    try {
      const digits = debouncedSearch.replace(/\D/g, "");
      const [recipientsData, usersData] = await Promise.all([
        api.getRecipients(token, digits.length >= 9 ? { search: debouncedSearch } : undefined).catch(() => []),
        api.getUsers(token).catch(() => []),
      ]);
      setRecipients(recipientsData);
      setStaffUsers(usersData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load directory.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [token, debouncedSearch]);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(searchQuery), 300);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  useEffect(() => {
    void fetchData();
  }, [fetchData]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await fetchData();
    if (onRefreshAll) {
      await onRefreshAll();
    }
  };

  const handleRegisterSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormSubmitting(true);
    setFormFeedback(null);

    try {
      const trimmedPhone = formPhone.trim();
      if (!trimmedPhone || trimmedPhone === "+263") {
        throw new Error("Enter a valid phone (e.g. +263771234567).");
      }
      const typedName = formName.trim();
      if (typedName && (typedName.length < 2 || typedName.length > 60)) {
        throw new Error("Name must be 2 to 60 characters.");
      }
      const typedVillage = formVillage.trim();
      if (typedVillage && (typedVillage.length < 2 || typedVillage.length > 60)) {
        throw new Error("Village must be 2 to 60 characters.");
      }

      await api.createRecipient(token, {
        name: formName.trim() || "Community Resident",
        phone_number: trimmedPhone,
        role: formRole,
        preferred_channel: formChannel,
        preferred_language: formLanguage,
        ward: formWard,
        village: formVillage.trim(),
        community_role: formCommunityRole,
        registration_status: "complete",
      });

      setFormFeedback({
        text: `${formName.trim() || "Community member"} has been registered for flood early warnings.`,
        type: "success",
      });

      // Reset form
      setFormName("");
      setFormPhone("+263");
      setFormRole("community");
      setFormChannel("sms");
      setFormLanguage("en");
      setFormVillage("");
      setFormWard("ward_1");
      setFormCommunityRole("community_member");

      await fetchData();
    } catch (err) {
      setFormFeedback({
        text: err instanceof Error ? err.message : "Registration failed.",
        type: "error",
      });
    } finally {
      setFormSubmitting(false);
    }
  };

  const setIksAccess = async (item: AlertRecipientRecord, patch: Partial<AlertRecipientRecord>) => {
    if (!token) return;
    try {
      const saved = await api.updateRecipient(token, item.id, patch);
      setRecipients((current) => current.map((row) => (row.id === saved.id ? { ...row, ...saved } : row)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The IKS setting could not be saved.");
    }
  };

  const handleOpenEdit = (item: AlertRecipientRecord) => {
    setEditingItem(item);
    setEditName(item.name || "");
    setNewPhone("");
    setEditRole(item.role);
    setEditChannel(item.preferred_channel);
    setEditLanguage(item.preferred_language);
    setEditWard(item.ward || "");
    setEditVillage(item.village || "");
    setEditCommunityRole(item.community_role || "");
    setEditRegistrationStatus(item.registration_status || "complete");
    setEditIsActive(item.is_active);
    setEditError(null);
  };

  const handleSaveEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingItem) return;
    setEditSaving(true);
    setEditError(null);

    try {
      await api.updateRecipient(token, editingItem.id, {
        name: editName.trim() || "Community Resident",
        role: editRole,
        preferred_channel: editChannel,
        preferred_language: editLanguage,
        ward: editWard,
        village: editVillage.trim(),
        community_role: editCommunityRole,
        registration_status: editRegistrationStatus,
        is_active: editIsActive,
      });
      if (newPhone.trim()) {
        await api.updateRecipientPhone(token, editingItem.id, newPhone.trim());
      }

      setEditingItem(null);
      await fetchData();
    } catch (err) {
      setEditError(err instanceof Error ? err.message : "Failed to update member.");
    } finally {
      setEditSaving(false);
    }
  };

  const handleToggleActive = async (item: AlertRecipientRecord) => {
    try {
      await api.updateRecipient(token, item.id, {
        is_active: !item.is_active,
      });
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    }
  };

  const handleDeleteRecipient = async (item: AlertRecipientRecord) => {
    if (!window.confirm(`Remove ${item.name} (${item.phone_number}) from the registry?`)) {
      return;
    }
    try {
      await api.deleteRecipient(token, item.id, true);
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete recipient.");
    }
  };

  const handleOpenEditStaff = (u: SessionUser) => {
    setEditingStaff(u);
    setEditStaffUsername(u.username);
    setEditStaffEmail(u.email || "");
    setEditStaffFirstName(u.first_name || "");
    setEditStaffLastName(u.last_name || "");
    setEditStaffRole(u.role);
    setEditStaffIsActive(u.is_active ?? true);
    setEditStaffPassword("");
    setEditStaffError(null);
  };

  const handleSaveEditStaff = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingStaff) return;
    setEditStaffSaving(true);
    setEditStaffError(null);

    try {
      const lookup = editingStaff.id ?? editingStaff.username;
      const payload: Partial<SessionUser> & { password?: string } = {
        username: editStaffUsername.trim(),
        email: editStaffEmail.trim(),
        first_name: editStaffFirstName.trim(),
        last_name: editStaffLastName.trim(),
        role: editStaffRole,
        is_active: editStaffIsActive,
      };
      if (editStaffPassword.trim()) {
        payload.password = editStaffPassword.trim();
      }

      await api.updateUser(token, lookup, payload);
      setEditingStaff(null);
      await fetchData();
      if (onRefreshAll) await onRefreshAll();
    } catch (err) {
      setEditStaffError(err instanceof Error ? err.message : "Failed to update staff operator.");
    } finally {
      setEditStaffSaving(false);
    }
  };

  const handleToggleStaffActive = async (u: SessionUser) => {
    if (u.username === currentUser.username) {
      alert("You cannot suspend your own account.");
      return;
    }
    const currentActive = u.is_active ?? true;
    try {
      const lookup = u.id ?? u.username;
      await api.updateUser(token, lookup, { is_active: !currentActive });
      await fetchData();
      if (onRefreshAll) await onRefreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change account status.");
    }
  };

  const handleDeleteStaff = async (u: SessionUser) => {
    if (u.username === currentUser.username) {
      alert("You cannot delete your own account.");
      return;
    }
    if (!window.confirm(`Delete operator '${u.username}'?`)) {
      return;
    }
    try {
      const lookup = u.id ?? u.username;
      await api.deleteUser(token, lookup, true);
      await fetchData();
      if (onRefreshAll) await onRefreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete operator account.");
    }
  };

  const handleCreateStaff = async (e: FormEvent) => {
    e.preventDefault();
    setNewStaffSubmitting(true);
    setNewStaffError(null);

    try {
      if (!newStaffUsername.trim()) {
        throw new Error("Username is required.");
      }
      if (!newStaffPassword.trim() || newStaffPassword.length < 6) {
        throw new Error("Password must be at least 6 characters.");
      }

      await api.createUser(token, {
        username: newStaffUsername.trim(),
        password: newStaffPassword.trim(),
        email: newStaffEmail.trim(),
        first_name: newStaffFirstName.trim(),
        last_name: newStaffLastName.trim(),
        role: newStaffRole,
        is_active: true,
      });

      setShowAddStaffModal(false);
      setNewStaffUsername("");
      setNewStaffPassword("");
      setNewStaffEmail("");
      setNewStaffFirstName("");
      setNewStaffLastName("");
      setNewStaffRole("rescue_coordinator");
      await fetchData();
      if (onRefreshAll) await onRefreshAll();
    } catch (err) {
      setNewStaffError(err instanceof Error ? err.message : "Failed to create staff account.");
    } finally {
      setNewStaffSubmitting(false);
    }
  };

  const handleExportCSV = () => {
    if (filteredRecipients.length === 0) return;

    const headers = [
      "ID",
      "Full Name",
      "Phone Number (masked)",
      "Role",
      "Channel",
      "Language",
      "Registered Via",
      "Ward",
      "Village",
      "Community role",
      "Registration",
      "Active Status",
      "Date Registered",
    ];

    const rows = filteredRecipients.map((r) => [
      r.id,
      `"${(r.name || "").replace(/"/g, '""')}"`,
      `"${r.phone_number}"`,
      r.role,
      r.preferred_channel,
      r.preferred_language,
      r.registered_via,
      `"${wardLabel(r.ward).replace(/"/g, '""')}"`,
      `"${(r.village || "").replace(/"/g, '""')}"`,
      `"${communityRoleLabel(r.community_role).replace(/"/g, '""')}"`,
      registrationLabel(r.registration_status),
      r.is_active ? "Active" : "Unsubscribed",
      r.created_at ? new Date(r.created_at).toISOString().split("T")[0] : "",
    ]);

    const csvContent = [headers.join(","), ...rows.map((row) => row.join(","))].join("\n");
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.setAttribute("href", url);
    link.setAttribute("download", `muzaguard_subscribers_${new Date().toISOString().split("T")[0]}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  // Filtered subscribers
  const filteredRecipients = useMemo(() => {
    return recipients.filter((item) => {
      // Search query
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim();
        const digits = q.replace(/\D/g, "");
        if (digits.length < 9) {
          const matchesName = (item.name || "").toLowerCase().includes(q);
          const matchesPhone = item.phone_number.toLowerCase().includes(q);
          const matchesVillage = (item.village || "").toLowerCase().includes(q);
          const matchesWard = wardLabel(item.ward).toLowerCase().includes(q);
          const matchesCommunityRole = communityRoleLabel(item.community_role).toLowerCase().includes(q);
          if (!matchesName && !matchesPhone && !matchesVillage && !matchesWard && !matchesCommunityRole) return false;
        }
      }
      // Role filter
      if (roleFilter !== "all" && item.role !== roleFilter) return false;
      // Channel filter
      if (channelFilter !== "all" && item.preferred_channel !== channelFilter) return false;
      // Source filter
      if (sourceFilter !== "all" && item.registered_via !== sourceFilter) return false;
      // Status filter
      if (statusFilter === "active" && !item.is_active) return false;
      if (statusFilter === "inactive" && item.is_active) return false;
      if (wardFilter !== "all" && (item.ward || "") !== wardFilter) return false;
      if (registrationFilter !== "all" && (item.registration_status || "complete") !== registrationFilter) return false;

      return true;
    });
  }, [recipients, searchQuery, roleFilter, channelFilter, sourceFilter, statusFilter, wardFilter, registrationFilter]);

  // Reset pagination to page 1 on filter changes
  useEffect(() => {
    setRecipientPage(1);
  }, [searchQuery, roleFilter, channelFilter, sourceFilter, statusFilter, wardFilter, registrationFilter]);

  // Paginated slices
  const paginatedRecipients = useMemo(() => {
    const start = (recipientPage - 1) * recipientPageSize;
    return filteredRecipients.slice(start, start + recipientPageSize);
  }, [filteredRecipients, recipientPage, recipientPageSize]);

  const paginatedStaff = useMemo(() => {
    const start = (staffPage - 1) * staffPageSize;
    return staffUsers.slice(start, start + staffPageSize);
  }, [staffUsers, staffPage, staffPageSize]);

  // Aggregate stats
  const totalSubscribers = recipients.length;
  const activeSubscribers = recipients.filter(
    (r) => r.is_active && (r.registration_status || "complete") === "complete"
  ).length;
  const smsCount = recipients.filter((r) => r.preferred_channel === "sms" || r.preferred_channel === "both").length;
  const whatsappCount = recipients.filter((r) => r.preferred_channel === "whatsapp" || r.preferred_channel === "both").length;
  const ussdRegistered = recipients.filter((r) => r.registered_via === "ussd").length;

  return (
    <div className="eoc-page">
      {/* Page Header */}
      <header className="eoc-page-header">
        <div>
          <span className="eoc-eyebrow">COMMUNITY</span>
          <h1 className="eoc-page-title">Directory</h1>
        </div>
        <div className="eoc-header-controls">
          <div className="eoc-pill-tabs">
            <button
              type="button"
              className={`pill-tab ${activeTab === "subscribers" ? "active" : ""}`}
              onClick={() => setActiveTab("subscribers")}
            >
              <Users size={14} style={{ display: "inline", marginRight: 5, verticalAlign: "-2px" }} />
              Subscribers ({recipients.length})
            </button>
            <button
              type="button"
              className={`pill-tab ${activeTab === "register" ? "active" : ""}`}
              onClick={() => setActiveTab("register")}
            >
              <UserPlus size={14} style={{ display: "inline", marginRight: 5, verticalAlign: "-2px" }} />
              Register Member
            </button>
            <button
              type="button"
              className={`pill-tab ${activeTab === "staff" ? "active" : ""}`}
              onClick={() => setActiveTab("staff")}
            >
              <Shield size={14} style={{ display: "inline", marginRight: 5, verticalAlign: "-2px" }} />
              EOC Staff ({staffUsers.length})
            </button>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleRefresh}
            disabled={refreshing}
            title="Refresh community records"
          >
            <RefreshCw size={14} className={refreshing ? "spin" : ""} />
            <span>{refreshing ? "Syncing..." : "Refresh"}</span>
          </button>
          {activeTab === "subscribers" && recipients.length > 0 && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleExportCSV}
              title="Download CSV"
            >
              <Download size={14} />
              <span>Export CSV</span>
            </button>
          )}
        </div>
      </header>

      {/* Global Alerts & Error Notices */}
      {error && (
        <div className="eoc-banner banner-danger" role="alert">
          <AlertCircle size={18} className="banner-icon" />
          <div className="banner-content">
            <strong>Error:</strong> {error}
          </div>
        </div>
      )}

      {/* Overview Statistics Cards */}
      <section className="eoc-metrics-grid" style={{ marginBottom: "20px" }}>
        <div className="eoc-panel metric-card">
          <span className="metric-label">REGISTERED</span>
          <div className="metric-val-wrap">
            <span className="metric-big-num">{totalSubscribers}</span>
            <Users size={22} className="text-muted" />
          </div>
          <div className="metric-hint">
            Muzarabani District
          </div>
        </div>

        <div className="eoc-panel metric-card">
          <span className="metric-label">ACTIVE</span>
          <div className="metric-val-wrap">
            <span className="metric-big-num" style={{ color: "var(--accent-emerald)" }}>
              {activeSubscribers}
            </span>
            <UserCheck size={22} style={{ color: "var(--accent-emerald)" }} />
          </div>
          <div className="metric-hint">
            {totalSubscribers > 0
              ? "Can receive warnings"
              : "Ready for broadcast"}
          </div>
        </div>

        <div className="eoc-panel metric-card">
          <span className="metric-label">CHANNELS</span>
          <div className="metric-val-wrap" style={{ gap: "10px" }}>
            <span style={{ fontSize: "1.1rem", fontWeight: 700 }}>
              <Smartphone size={16} style={{ display: "inline", verticalAlign: "-2px", color: "var(--accent-cyan)" }} /> {smsCount} SMS
            </span>
            <span style={{ fontSize: "1.1rem", fontWeight: 700, color: "var(--accent-emerald)" }}>
              <MessageSquare size={16} style={{ display: "inline", verticalAlign: "-2px" }} /> {whatsappCount} WA
            </span>
          </div>
          <div className="metric-hint">
            SMS and WhatsApp
          </div>
        </div>

        <div className="eoc-panel metric-card">
          <span className="metric-label">USSD (*384#)</span>
          <div className="metric-val-wrap">
            <span className="metric-big-num" style={{ color: "var(--accent-blue)" }}>
              {ussdRegistered}
            </span>
            <Radio size={22} style={{ color: "var(--accent-blue)" }} />
          </div>
          <div className="metric-hint">
            Self-registered by USSD
          </div>
        </div>
      </section>

      {/* TAB 1: SUBSCRIBERS DIRECTORY */}
      {activeTab === "subscribers" && (
        <section className="eoc-panel" style={{ padding: "18px 20px" }}>
          {/* Filters Bar */}
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              gap: "12px",
              justifyContent: "space-between",
              alignItems: "center",
              marginBottom: "18px",
            }}
          >
            {/* Search Box */}
            <div className="search-box" style={{ flex: "1 1 260px", maxWidth: "380px" }}>
              <Search size={16} className="search-icon" />
              <input
                type="text"
                className="search-input"
                placeholder="Search name, phone, village…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery("")}
                  style={{ background: "none", border: "none", cursor: "pointer", padding: "4px" }}
                >
                  <X size={14} className="text-muted" />
                </button>
              )}
            </div>

            {/* Dropdown Filters */}
            <div style={{ display: "flex", flexWrap: "wrap", gap: "10px", alignItems: "center" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                <Filter size={14} className="text-muted" />
                <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "var(--text-muted)" }}>Filters:</span>
              </div>

              {/* Role filter */}
              <select
                className="form-input"
                style={{ padding: "6px 10px", fontSize: "0.8rem", width: "auto" }}
                value={roleFilter}
                onChange={(e) => setRoleFilter(e.target.value)}
              >
                <option value="all">All Roles</option>
                <option value="community">Community Residents</option>
                <option value="primary">Primary Coordinators</option>
                <option value="secondary">Secondary Escalation</option>
              </select>

              {/* Channel filter */}
              <select
                className="form-input"
                style={{ padding: "6px 10px", fontSize: "0.8rem", width: "auto" }}
                value={channelFilter}
                onChange={(e) => setChannelFilter(e.target.value)}
              >
                <option value="all">All Channels</option>
                <option value="sms">SMS Only</option>
                <option value="whatsapp">WhatsApp Only</option>
                <option value="both">Both (SMS & WA)</option>
              </select>

              {/* Source filter */}
              <select
                className="form-input"
                style={{ padding: "6px 10px", fontSize: "0.8rem", width: "auto" }}
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
              >
                <option value="all">All Sources</option>
                <option value="ussd">USSD (*384#)</option>
                <option value="web">Web / Admin</option>
                <option value="sms">SMS</option>
                <option value="whatsapp">WhatsApp</option>
              </select>

              {/* Status filter */}
              <select
                className="form-input"
                style={{ padding: "6px 10px", fontSize: "0.8rem", width: "auto" }}
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="all">All subscriptions</option>
                <option value="active">Active Only</option>
                <option value="inactive">Unsubscribed</option>
              </select>

              <select
                className="form-input"
                style={{ padding: "6px 10px", fontSize: "0.8rem", width: "auto" }}
                value={wardFilter}
                onChange={(e) => setWardFilter(e.target.value)}
                aria-label="Filter by ward"
              >
                <option value="all">All wards</option>
                <option value="ward_1">Chadereka Ward 1</option>
                <option value="other">Other</option>
              </select>

              <select
                className="form-input"
                style={{ padding: "6px 10px", fontSize: "0.8rem", width: "auto" }}
                value={registrationFilter}
                onChange={(e) => setRegistrationFilter(e.target.value)}
                aria-label="Filter by registration status"
              >
                <option value="all">All registration statuses</option>
                <option value="complete">Complete</option>
                <option value="in_progress">In progress</option>
              </select>

              {(searchQuery || roleFilter !== "all" || channelFilter !== "all" || sourceFilter !== "all" || statusFilter !== "all" || wardFilter !== "all" || registrationFilter !== "all") && (
                <button
                  type="button"
                  className="btn btn-dark btn-sm"
                  onClick={() => {
                    setSearchQuery("");
                    setRoleFilter("all");
                    setChannelFilter("all");
                    setSourceFilter("all");
                    setStatusFilter("all");
                    setWardFilter("all");
                    setRegistrationFilter("all");
                  }}
                  title="Reset all filters"
                >
                  Reset
                </button>
              )}
            </div>
          </div>

          {/* Directory Count Notice */}
          <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", marginBottom: "12px" }}>
            Showing <strong>{filteredRecipients.length}</strong> of {recipients.length} registered contacts
          </div>

          {/* Table */}
          {loading ? (
            <div style={{ textAlign: "center", padding: "40px 0", color: "var(--text-muted)" }}>
              <RefreshCw size={24} className="spin" style={{ marginBottom: "8px" }} />
              <div>Loading community records...</div>
            </div>
          ) : filteredRecipients.length === 0 ? (
            <div
              style={{
                textAlign: "center",
                padding: "48px 20px",
                backgroundColor: "#f8fafc",
                borderRadius: "8px",
                border: "1px dashed #cbd5e1",
              }}
            >
              <Users size={36} className="text-muted" style={{ marginBottom: "10px" }} />
              <h3 style={{ margin: "0 0 6px 0", fontSize: "1rem" }}>No Community Members Found</h3>
              <p style={{ color: "var(--text-muted)", fontSize: "0.85rem", maxWidth: "420px", margin: "0 auto 16px" }}>
                {searchQuery || roleFilter !== "all" || channelFilter !== "all" || sourceFilter !== "all" || statusFilter !== "all" || wardFilter !== "all" || registrationFilter !== "all"
                  ? "No matches. Clear filters to reset."
                  : "No members yet. Use USSD (*384#) or register here."}
              </p>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => setActiveTab("register")}
              >
                <UserPlus size={14} />
                <span>Register First Community Member</span>
              </button>
            </div>
          ) : (
            <div className="table-responsive">
              <table className="eoc-table">
                <thead>
                  <tr>
                    <th>RESIDENT / CONTACT</th>
                    <th>MOBILE NUMBER (MASKED)</th>
                    <th>WARD</th>
                    <th>VILLAGE</th>
                    <th>COMMUNITY ROLE</th>
                    <th>REGISTRATION</th>
                    <th>ALERT ROLE</th>
                    <th>CHANNEL</th>
                    <th>LANGUAGE</th>
                    <th>REGISTERED VIA</th>
                    <th>STATUS</th>
                    <th>JOINED</th>
                    {canManage && <th style={{ textAlign: "right" }}>ACTIONS</th>}
                  </tr>
                </thead>
                <tbody>
                  {paginatedRecipients.map((item) => {
                    return (
                      <tr key={item.id}>
                        {/* Name & Village */}
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                            <div
                              style={{
                                width: "32px",
                                height: "32px",
                                borderRadius: "50%",
                                backgroundColor: item.role === "primary" ? "#dbeafe" : item.role === "secondary" ? "#fef3c7" : "#e2e8f0",
                                color: item.role === "primary" ? "#1d4ed8" : item.role === "secondary" ? "#b45309" : "#475569",
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "center",
                                fontWeight: 700,
                                fontSize: "0.85rem",
                                flexShrink: 0,
                              }}
                            >
                              {(item.name || "C").charAt(0).toUpperCase()}
                            </div>
                            <div>
                              <strong style={{ display: "block", fontSize: "0.88rem" }}>
                                {item.name || (item.registration_status === "in_progress" ? "Registration in progress" : "Community Resident")}
                              </strong>
                            </div>
                          </div>
                        </td>

                        {/* Phone */}
                        <td>
                          <code style={{ fontSize: "0.82rem", fontWeight: 600 }}>{item.phone_number}</code>
                        </td>

                        <td style={{ fontSize: "0.82rem" }}>{wardLabel(item.ward)}</td>
                        <td style={{ fontSize: "0.82rem" }}>{item.village || "—"}</td>
                        <td style={{ fontSize: "0.82rem" }}>
                          {communityRoleLabel(item.community_role)}
                          {item.iks_banned ? (
                            <span className="badge badge-risk-high badge-sm" style={{ marginLeft: 6 }}>IKS banned</span>
                          ) : null}
                        </td>
                        <td>
                          <span
                            className="badge"
                            style={{
                              backgroundColor: item.registration_status === "in_progress" ? "#fef3c7" : "#dcfce7",
                              color: item.registration_status === "in_progress" ? "#92400e" : "#166534",
                            }}
                          >
                            {registrationLabel(item.registration_status)}
                          </span>
                        </td>

                        {/* Role */}
                        <td>
                          {item.role === "primary" && (
                            <span className="badge" style={{ backgroundColor: "#dbeafe", color: "#1e40af" }}>
                              Primary Coordinator
                            </span>
                          )}
                          {item.role === "secondary" && (
                            <span className="badge" style={{ backgroundColor: "#fef3c7", color: "#92400e" }}>
                              Secondary Escalation
                            </span>
                          )}
                          {item.role === "community" && (
                            <span className="badge badge-muted">
                              Community Resident
                            </span>
                          )}
                        </td>

                        {/* Preferred Channel */}
                        <td>
                          {item.preferred_channel === "sms" && (
                            <span className="badge badge-sms">
                              <Smartphone size={12} style={{ display: "inline", verticalAlign: "-1px", marginRight: 3 }} />
                              SMS
                            </span>
                          )}
                          {item.preferred_channel === "whatsapp" && (
                            <span className="badge badge-whatsapp">
                              <MessageSquare size={12} style={{ display: "inline", verticalAlign: "-1px", marginRight: 3 }} />
                              WhatsApp
                            </span>
                          )}
                          {item.preferred_channel === "both" && (
                            <span className="badge" style={{ backgroundColor: "#ede9fe", color: "#5b21b6" }}>
                              SMS + WhatsApp
                            </span>
                          )}
                        </td>

                        {/* Preferred Language */}
                        <td>
                          <span style={{ fontSize: "0.8rem", textTransform: "uppercase", fontWeight: 600 }}>
                            {item.preferred_language === "sn" ? "ChiShona" : "English"}
                          </span>
                        </td>

                        {/* Registered Via */}
                        <td>
                          {item.registered_via === "ussd" && (
                            <span className="badge badge-ussd" title="Registered via Africa's Talking USSD">
                              USSD (*384#)
                            </span>
                          )}
                          {item.registered_via === "web" && (
                            <span className="badge" style={{ backgroundColor: "#e0f2fe", color: "#0369a1" }}>
                              Web / Admin
                            </span>
                          )}
                          {item.registered_via === "whatsapp" && (
                            <span className="badge badge-whatsapp">
                              WhatsApp Bot
                            </span>
                          )}
                          {item.registered_via === "sms" && (
                            <span className="badge badge-sms">
                              SMS Reply
                            </span>
                          )}
                        </td>

                        {/* Status */}
                        <td>
                          {item.is_active ? (
                            <span
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "5px",
                                fontSize: "0.78rem",
                                fontWeight: 600,
                                color: "var(--accent-emerald)",
                              }}
                            >
                              <span
                                style={{
                                  width: "8px",
                                  height: "8px",
                                  borderRadius: "50%",
                                  backgroundColor: "var(--accent-emerald)",
                                  display: "inline-block",
                                }}
                              />
                              Active
                            </span>
                          ) : (
                            <span
                              style={{
                                display: "inline-flex",
                                alignItems: "center",
                                gap: "5px",
                                fontSize: "0.78rem",
                                fontWeight: 600,
                                color: "var(--text-muted)",
                              }}
                            >
                              <span
                                style={{
                                  width: "8px",
                                  height: "8px",
                                  borderRadius: "50%",
                                  backgroundColor: "#94a3b8",
                                  display: "inline-block",
                                }}
                              />
                              Unsubscribed
                            </span>
                          )}
                        </td>

                        {/* Date Joined */}
                        <td style={{ fontSize: "0.75rem", color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                          {item.created_at ? new Date(item.created_at).toLocaleDateString() : "—"}
                        </td>

                        {/* Actions */}
                        {canManage && (
                          <td style={{ textAlign: "right" }}>
                            <div style={{ display: "inline-flex", gap: "6px" }}>
                              {item.community_role === "iks_provider" ? (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                  onClick={() => void setIksAccess(item, { community_role: "community_member" })}
                                >
                                  Revoke IKS provider
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                  onClick={() => void setIksAccess(item, { community_role: "iks_provider", iks_banned: false })}
                                >
                                  Grant IKS provider
                                </button>
                              )}
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                onClick={() => void setIksAccess(item, { iks_banned: !item.iks_banned })}
                              >
                                {item.iks_banned ? "Unban" : "Ban IKS"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-dark btn-sm"
                                style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                onClick={() => handleOpenEdit(item)}
                                title="Edit contact details"
                              >
                                <Edit2 size={13} />
                              </button>
                              <button
                                type="button"
                                className="btn btn-dark btn-sm"
                                style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                onClick={() => handleToggleActive(item)}
                                title={item.is_active ? "Unsubscribe member" : "Reactivate member"}
                              >
                                {item.is_active ? "Pause" : "Activate"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-danger btn-sm"
                                style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                onClick={() => handleDeleteRecipient(item)}
                                title="Delete from registry"
                              >
                                <Trash2 size={13} />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {filteredRecipients.length > 0 && (
            <Pagination
              currentPage={recipientPage}
              totalItems={filteredRecipients.length}
              pageSize={recipientPageSize}
              onPageChange={setRecipientPage}
              onPageSizeChange={setRecipientPageSize}
              pageSizeOptions={[10, 25, 50, 100, 250]}
              itemLabel="community members"
            />
          )}
        </section>
      )}

      {/* TAB 2: REGISTER NEW MEMBER FORM */}
      {activeTab === "register" && (
        <section className="eoc-panel" style={{ padding: "24px 28px", maxWidth: "780px" }}>
          <div style={{ marginBottom: "20px" }}>
            <h2 style={{ fontSize: "1.15rem", margin: "0 0 6px 0" }}>Register member</h2>
            <p style={{ color: "var(--text-muted)", fontSize: "0.85rem", margin: 0 }} title="Public SMS needs coordinator approval.">
              Add a subscriber for bilingual warnings.
            </p>
          </div>

          {formFeedback && (
            <div
              className={`eoc-banner banner-${formFeedback.type === "success" ? "success" : "danger"}`}
              style={{ marginBottom: "20px" }}
              role="alert"
            >
              {formFeedback.type === "success" ? <CheckCircle2 size={18} /> : <AlertCircle size={18} />}
              <div className="banner-content">{formFeedback.text}</div>
            </div>
          )}

          <form onSubmit={handleRegisterSubmit}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "16px", marginBottom: "16px" }}>
              {/* Resident Full Name */}
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Full name
                </label>
                <input
                  type="text"
                  className="form-input"
                  placeholder="e.g., Tendai Moyo"
                  minLength={2}
                  maxLength={60}
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                />
              </div>

              {/* Phone */}
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Phone <span style={{ color: "red" }}>*</span>
                </label>
                <div style={{ position: "relative" }}>
                  <input
                    type="tel"
                    className="form-input"
                    placeholder="+263771234567 or 0771234567"
                    required
                    value={formPhone}
                    onChange={(e) => setFormPhone(e.target.value)}
                  />
                  <Phone size={15} style={{ position: "absolute", right: "12px", top: "12px", color: "var(--text-muted)" }} />
                </div>
                <span style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: "4px", display: "block" }}>
                  +263 7X… (Econet, NetOne, Telecel)
                </span>
              </div>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "16px", marginBottom: "16px" }}>
              {/* Alert Role */}
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Routing role
                </label>
                <select
                  className="form-input"
                  value={formRole}
                  onChange={(e) => setFormRole(e.target.value)}
                >
                  <option value="community">Community Resident</option>
                  <option value="primary">Primary Coordinator</option>
                  <option value="secondary">Secondary Escalation</option>
                </select>
              </div>

              {/* Preferred Channel */}
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Alert Channel
                </label>
                <select
                  className="form-input"
                  value={formChannel}
                  onChange={(e) => setFormChannel(e.target.value)}
                >
                  <option value="sms">SMS Only (Recommended for 2G)</option>
                  <option value="whatsapp">WhatsApp (Rich message & media)</option>
                  <option value="both">Both SMS & WhatsApp</option>
                </select>
              </div>

              {/* Preferred Language */}
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Language Preference
                </label>
                <select
                  className="form-input"
                  value={formLanguage}
                  onChange={(e) => setFormLanguage(e.target.value)}
                >
                  <option value="en">English (Default)</option>
                  <option value="sn">ChiShona</option>
                </select>
              </div>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "16px", marginBottom: "16px" }}>
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Ward
                </label>
                <select className="form-input" value={formWard} onChange={(e) => setFormWard(e.target.value)}>
                  <option value="ward_1">Chadereka Ward 1</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Village
                </label>
                <input
                  type="text"
                  className="form-input"
                  placeholder="e.g. Mapurazi"
                  minLength={2}
                  maxLength={60}
                  value={formVillage}
                  onChange={(e) => setFormVillage(e.target.value)}
                />
              </div>
              <div>
                <label className="form-label" style={{ display: "block", marginBottom: "6px", fontSize: "0.82rem", fontWeight: 600 }}>
                  Community role
                </label>
                <select
                  className="form-input"
                  value={formCommunityRole}
                  onChange={(e) => setFormCommunityRole(e.target.value)}
                >
                  <option value="community_member">Resident (warnings only)</option>
                  <option value="ngo_partner">NGO partner (warnings only)</option>
                  <option value="village_head">Village headman</option>
                  <option value="ward_coordinator">Chief</option>
                  <option value="iks_provider">IKS provider</option>
                </select>
                <span style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: "4px", display: "block" }}>
                  Village headman, chief, and IKS provider file flood signs. Residents and NGO partners receive warnings only.
                </span>
              </div>
            </div>

            {/* Submit Action */}
            <div style={{ display: "flex", gap: "10px" }}>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={formSubmitting}
              >
                <PlusCircle size={16} />
                <span>{formSubmitting ? "Registering Member..." : "Save & Activate Subscriber"}</span>
              </button>
              <button
                type="button"
                className="btn btn-dark"
                onClick={() => setActiveTab("subscribers")}
              >
                Cancel
              </button>
            </div>
          </form>
        </section>
      )}

      {/* TAB 3: EOC OPERATORS & SYSTEM USERS */}
      {activeTab === "staff" && (
        <section className="eoc-panel" style={{ padding: "20px 24px" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "18px", flexWrap: "wrap", gap: "12px" }}>
            <div>
              <h2 style={{ fontSize: "1.15rem", margin: "0 0 6px 0" }}>EOC staff</h2>
              <p style={{ color: "var(--text-muted)", fontSize: "0.85rem", margin: 0 }}>
                Operators with dashboard login.
              </p>
            </div>
            {canManage && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => setShowAddStaffModal(true)}
                style={{ display: "inline-flex", alignItems: "center", gap: "6px" }}
              >
                <UserPlus size={14} />
                <span>Add EOC Operator</span>
              </button>
            )}
          </div>

          <div className="table-responsive">
            <table className="eoc-table">
              <thead>
                <tr>
                  <th>OPERATOR / USERNAME</th>
                  <th>EOC ROLE</th>
                  <th>ACCESS LEVEL & PERMISSIONS</th>
                  <th>ACCOUNT STATUS</th>
                  {canManage && <th style={{ textAlign: "right" }}>ACTIONS</th>}
                </tr>
              </thead>
              <tbody>
                {staffUsers.length === 0 ? (
                  <tr>
                    <td>
                      <strong>{currentUser.username}</strong> (Current Session)
                    </td>
                    <td>
                      <span className="badge" style={{ backgroundColor: "#dbeafe", color: "#1e40af" }}>
                        {currentUser.role.toUpperCase()}
                      </span>
                    </td>
                    <td style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
                      Full ops & approval
                    </td>
                    <td>
                      <span style={{ color: "var(--accent-emerald)", fontWeight: 600, fontSize: "0.8rem" }}>
                        Active Session
                      </span>
                    </td>
                    {canManage && (
                      <td style={{ textAlign: "right" }}>
                        <button
                          type="button"
                          className="btn btn-dark btn-sm"
                          style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                          onClick={() => handleOpenEditStaff(currentUser)}
                        >
                          <Edit2 size={13} />
                          <span style={{ marginLeft: "4px" }}>Edit Profile</span>
                        </button>
                      </td>
                    )}
                  </tr>
                ) : (
                  paginatedStaff.map((u) => {
                    const isSelf = u.username === currentUser.username;
                    const isActive = u.is_active !== false;
                    return (
                      <tr key={u.username} style={{ opacity: isActive ? 1 : 0.65 }}>
                        <td>
                          <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                            <div
                              style={{
                                width: "32px",
                                height: "32px",
                                borderRadius: "50%",
                                backgroundColor: u.role === "admin" ? "#fef3c7" : "#dbeafe",
                                color: u.role === "admin" ? "#b45309" : "#1e40af",
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "center",
                                fontWeight: 700,
                                fontSize: "0.85rem",
                              }}
                            >
                              {u.username.charAt(0).toUpperCase()}
                            </div>
                            <div>
                              <strong style={{ display: "block", fontSize: "0.88rem" }}>
                                {u.username} {isSelf && <span style={{ color: "var(--text-muted)", fontWeight: 400 }}>(You)</span>}
                              </strong>
                              {u.email ? (
                                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                                  {u.email}
                                </span>
                              ) : (
                                (u.first_name || u.last_name) && (
                                  <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                                    {[u.first_name, u.last_name].filter(Boolean).join(" ")}
                                  </span>
                                )
                              )}
                            </div>
                          </div>
                        </td>
                        <td>
                          {u.role === "admin" && (
                            <span className="badge" style={{ backgroundColor: "#fef3c7", color: "#b45309" }}>
                              ADMINISTRATOR
                            </span>
                          )}
                          {u.role === "rescue_coordinator" && (
                            <span className="badge" style={{ backgroundColor: "#dbeafe", color: "#1e40af" }}>
                              RESCUE COORDINATOR
                            </span>
                          )}
                          {u.role === "viewer" && (
                            <span className="badge badge-muted">
                              VIEWER
                            </span>
                          )}
                        </td>
                        <td style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
                          {u.role === "admin" && "Admin, gateways, and users."}
                          {u.role === "rescue_coordinator" && "Approve alerts and record IKS signs."}
                          {u.role === "viewer" && "Read-only views."}
                        </td>
                        <td>
                          <span
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: "5px",
                              fontSize: "0.78rem",
                              fontWeight: 600,
                              color: isActive ? "var(--accent-emerald)" : "#ef4444",
                            }}
                          >
                            <span
                              style={{
                                width: "8px",
                                height: "8px",
                                borderRadius: "50%",
                                backgroundColor: isActive ? "var(--accent-emerald)" : "#ef4444",
                              }}
                            />
                            {isActive ? "Active Account" : "Suspended"}
                          </span>
                        </td>
                        {canManage && (
                          <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                            <div style={{ display: "inline-flex", gap: "6px" }}>
                              <button
                                type="button"
                                className="btn btn-dark btn-sm"
                                style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                onClick={() => handleOpenEditStaff(u)}
                                title="Edit operator"
                              >
                                <Edit2 size={13} />
                                <span style={{ marginLeft: "4px" }}>Edit</span>
                              </button>
                              {!isSelf && (
                                <button
                                  type="button"
                                  className="btn btn-dark btn-sm"
                                  style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                  onClick={() => handleToggleStaffActive(u)}
                                  title={isActive ? "Suspend operator login" : "Re-activate operator login"}
                                >
                                  {isActive ? "Pause" : "Activate"}
                                </button>
                              )}
                              {!isSelf && currentUser.role === "admin" && (
                                <button
                                  type="button"
                                  className="btn btn-danger btn-sm"
                                  style={{ padding: "4px 8px", fontSize: "0.75rem" }}
                                  onClick={() => handleDeleteStaff(u)}
                                  title="Delete operator"
                                >
                                  <Trash2 size={13} />
                                </button>
                              )}
                            </div>
                          </td>
                        )}
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          {staffUsers.length > 0 && (
            <Pagination
              currentPage={staffPage}
              totalItems={staffUsers.length}
              pageSize={staffPageSize}
              onPageChange={setStaffPage}
              onPageSizeChange={setStaffPageSize}
              pageSizeOptions={[10, 25, 50]}
              itemLabel="staff operators"
            />
          )}
        </section>
      )}

      {/* EDIT MODAL */}
      {editingItem && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: "rgba(15, 23, 42, 0.6)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 9999,
            padding: "20px",
          }}
        >
          <div
            className="eoc-panel"
            style={{
              width: "100%",
              maxWidth: "540px",
              padding: "24px 28px",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "18px" }}>
              <h3 style={{ margin: 0, fontSize: "1.1rem" }}>Edit Member Record</h3>
              <button
                type="button"
                onClick={() => setEditingItem(null)}
                style={{ background: "none", border: "none", cursor: "pointer", padding: "4px" }}
              >
                <X size={18} className="text-muted" />
              </button>
            </div>

            {editError && (
              <div className="eoc-banner banner-danger" style={{ marginBottom: "14px" }}>
                <AlertCircle size={16} />
                <div className="banner-content">{editError}</div>
              </div>
            )}

            <form onSubmit={handleSaveEdit}>
              <div style={{ marginBottom: "12px" }}>
                <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                  Contact Name
                </label>
                <input
                  type="text"
                  className="form-input"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  minLength={2}
                  maxLength={60}
                  required
                />
              </div>

              <div style={{ marginBottom: "12px" }}>
                <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                  Current number
                </label>
                <input
                  type="text"
                  className="form-input"
                  value={editingItem.phone_number || "Hidden"}
                  readOnly
                />
              </div>

              <div style={{ marginBottom: "12px" }}>
                <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                  New phone number
                </label>
                <input
                  type="tel"
                  className="form-input"
                  value={newPhone}
                  onChange={(e) => setNewPhone(e.target.value)}
                  placeholder="+263771234567"
                />
                <span style={{ display: "block", marginTop: "4px", fontSize: "0.75rem", color: "var(--text-muted)" }}>
                  Blank keeps current number (stored encrypted).
                </span>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "12px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Routing role
                  </label>
                  <select
                    className="form-input"
                    value={editRole}
                    onChange={(e) => setEditRole(e.target.value)}
                  >
                    <option value="community">Community Resident</option>
                    <option value="primary">Primary Coordinator</option>
                    <option value="secondary">Secondary Escalation</option>
                  </select>
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Alert Channel
                  </label>
                  <select
                    className="form-input"
                    value={editChannel}
                    onChange={(e) => setEditChannel(e.target.value)}
                  >
                    <option value="sms">SMS</option>
                    <option value="whatsapp">WhatsApp</option>
                    <option value="both">Both (SMS & WhatsApp)</option>
                  </select>
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "16px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Language
                  </label>
                  <select
                    className="form-input"
                    value={editLanguage}
                    onChange={(e) => setEditLanguage(e.target.value)}
                  >
                    <option value="en">English (Default)</option>
                    <option value="sn">ChiShona</option>
                  </select>
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Subscription Status
                  </label>
                  <select
                    className="form-input"
                    value={editIsActive ? "active" : "inactive"}
                    onChange={(e) => setEditIsActive(e.target.value === "active")}
                  >
                    <option value="active">Active (Receiving Warnings)</option>
                    <option value="inactive">Unsubscribed (Paused)</option>
                  </select>
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "12px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Ward
                  </label>
                  <select className="form-input" value={editWard} onChange={(e) => setEditWard(e.target.value)}>
                    <option value="">Not set</option>
                    <option value="ward_1">Chadereka Ward 1</option>
                    <option value="other">Other</option>
                  </select>
                </div>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Village
                  </label>
                  <input
                    type="text"
                    className="form-input"
                    value={editVillage}
                    maxLength={60}
                    onChange={(e) => setEditVillage(e.target.value)}
                  />
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "20px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Community role
                  </label>
                  <select
                    className="form-input"
                    value={editCommunityRole}
                    onChange={(e) => setEditCommunityRole(e.target.value)}
                  >
                    <option value="">Not set</option>
                    <option value="community_member">Resident (warnings only)</option>
                    <option value="ngo_partner">NGO partner (warnings only)</option>
                    <option value="village_head">Village headman</option>
                    <option value="ward_coordinator">Chief</option>
                    <option value="iks_provider">IKS provider</option>
                  </select>
                  <span style={{ display: "block", marginTop: "4px", fontSize: "0.75rem", color: "var(--text-muted)" }}>
                    Village headman, chief, and IKS provider file flood signs. Residents and NGO partners receive warnings only.
                  </span>
                </div>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Registration
                  </label>
                  <select
                    className="form-input"
                    value={editRegistrationStatus}
                    onChange={(e) => setEditRegistrationStatus(e.target.value)}
                  >
                    <option value="complete">Complete</option>
                    <option value="in_progress">In progress</option>
                  </select>
                </div>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
                <button
                  type="button"
                  className="btn btn-dark btn-sm"
                  onClick={() => setEditingItem(null)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={editSaving}
                >
                  {editSaving ? "Saving..." : "Save Changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* EDIT STAFF MODAL */}
      {editingStaff && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: "rgba(15, 23, 42, 0.6)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 9999,
            padding: "20px",
          }}
        >
          <div
            className="eoc-panel"
            style={{
              width: "100%",
              maxWidth: "520px",
              padding: "24px 28px",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.2)",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "18px" }}>
              <div>
                <h3 style={{ margin: 0, fontSize: "1.1rem" }}>Edit: {editingStaff.username}</h3>
                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                  Update role or password.
                </span>
              </div>
              <button
                type="button"
                onClick={() => setEditingStaff(null)}
                style={{ background: "none", border: "none", cursor: "pointer", padding: "4px" }}
              >
                <X size={18} className="text-muted" />
              </button>
            </div>

            {editStaffError && (
              <div className="eoc-banner banner-danger" style={{ marginBottom: "14px" }}>
                <AlertCircle size={16} />
                <div className="banner-content">{editStaffError}</div>
              </div>
            )}

            <form onSubmit={handleSaveEditStaff}>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "12px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Username
                  </label>
                  <input
                    type="text"
                    className="form-input"
                    value={editStaffUsername}
                    onChange={(e) => setEditStaffUsername(e.target.value)}
                    required
                  />
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Email Address
                  </label>
                  <input
                    type="email"
                    className="form-input"
                    value={editStaffEmail}
                    onChange={(e) => setEditStaffEmail(e.target.value)}
                    placeholder="user@muzaguard.org"
                  />
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "12px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    First Name
                  </label>
                  <input
                    type="text"
                    className="form-input"
                    value={editStaffFirstName}
                    onChange={(e) => setEditStaffFirstName(e.target.value)}
                  />
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Last Name
                  </label>
                  <input
                    type="text"
                    className="form-input"
                    value={editStaffLastName}
                    onChange={(e) => setEditStaffLastName(e.target.value)}
                  />
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "12px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    EOC Operator Role
                  </label>
                  <select
                    className="form-input"
                    value={editStaffRole}
                    onChange={(e) => setEditStaffRole(e.target.value as "admin" | "rescue_coordinator" | "viewer")}
                  >
                    <option value="viewer">Viewer (Read-only monitoring)</option>
                    <option value="rescue_coordinator">Rescue Coordinator (Alerts & IKS)</option>
                    <option value="admin">Administrator (Full Control)</option>
                  </select>
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Account Status
                  </label>
                  <select
                    className="form-input"
                    value={editStaffIsActive ? "active" : "inactive"}
                    onChange={(e) => setEditStaffIsActive(e.target.value === "active")}
                  >
                    <option value="active">Active (Permitted Login)</option>
                    <option value="inactive">Suspended (Login Blocked)</option>
                  </select>
                </div>
              </div>

              <div style={{ marginBottom: "20px" }}>
                <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                  Reset Password <span style={{ fontWeight: 400, color: "var(--text-muted)" }}>(Leave blank to keep current)</span>
                </label>
                <input
                  type="password"
                  className="form-input"
                  value={editStaffPassword}
                  onChange={(e) => setEditStaffPassword(e.target.value)}
                  placeholder="New password (min 6)"
                  autoComplete="new-password"
                />
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
                <button
                  type="button"
                  className="btn btn-dark btn-sm"
                  onClick={() => setEditingStaff(null)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={editStaffSaving}
                >
                  {editStaffSaving ? "Saving Operator..." : "Save Operator Changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ADD STAFF MODAL */}
      {showAddStaffModal && (
        <div
          style={{
            position: "fixed",
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: "rgba(15, 23, 42, 0.6)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 9999,
            padding: "20px",
          }}
        >
          <div
            className="eoc-panel"
            style={{
              width: "100%",
              maxWidth: "520px",
              padding: "24px 28px",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.2)",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "18px" }}>
              <div>
                <h3 style={{ margin: 0, fontSize: "1.1rem" }}>Create New EOC Operator</h3>
                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                  Create dashboard login.
                </span>
              </div>
              <button
                type="button"
                onClick={() => setShowAddStaffModal(false)}
                style={{ background: "none", border: "none", cursor: "pointer", padding: "4px" }}
              >
                <X size={18} className="text-muted" />
              </button>
            </div>

            {newStaffError && (
              <div className="eoc-banner banner-danger" style={{ marginBottom: "14px" }}>
                <AlertCircle size={16} />
                <div className="banner-content">{newStaffError}</div>
              </div>
            )}

            <form onSubmit={handleCreateStaff}>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "12px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Username *
                  </label>
                  <input
                    type="text"
                    className="form-input"
                    value={newStaffUsername}
                    onChange={(e) => setNewStaffUsername(e.target.value)}
                    placeholder="e.g. jmutasa"
                    required
                  />
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Password *
                  </label>
                  <input
                    type="password"
                    className="form-input"
                    value={newStaffPassword}
                    onChange={(e) => setNewStaffPassword(e.target.value)}
                    placeholder="Min 6 characters"
                    required
                    autoComplete="new-password"
                  />
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "12px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    First Name
                  </label>
                  <input
                    type="text"
                    className="form-input"
                    value={newStaffFirstName}
                    onChange={(e) => setNewStaffFirstName(e.target.value)}
                  />
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Last Name
                  </label>
                  <input
                    type="text"
                    className="form-input"
                    value={newStaffLastName}
                    onChange={(e) => setNewStaffLastName(e.target.value)}
                  />
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "20px" }}>
                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    EOC Operator Role
                  </label>
                  <select
                    className="form-input"
                    value={newStaffRole}
                    onChange={(e) => setNewStaffRole(e.target.value as "admin" | "rescue_coordinator" | "viewer")}
                  >
                    <option value="rescue_coordinator">Rescue Coordinator</option>
                    <option value="viewer">Viewer (Read-only)</option>
                    <option value="admin">Administrator (Full Control)</option>
                  </select>
                </div>

                <div>
                  <label className="form-label" style={{ display: "block", marginBottom: "4px", fontSize: "0.8rem", fontWeight: 600 }}>
                    Email Address
                  </label>
                  <input
                    type="email"
                    className="form-input"
                    value={newStaffEmail}
                    onChange={(e) => setNewStaffEmail(e.target.value)}
                    placeholder="operator@muzaguard.org"
                  />
                </div>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
                <button
                  type="button"
                  className="btn btn-dark btn-sm"
                  onClick={() => setShowAddStaffModal(false)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={newStaffSubmitting}
                >
                  {newStaffSubmitting ? "Creating Operator..." : "Create Operator Account"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
