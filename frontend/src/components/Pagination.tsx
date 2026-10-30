import React from "react";
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";

export interface PaginationProps {
  currentPage: number;
  totalItems: number;
  pageSize: number;
  onPageChange: (newPage: number) => void;
  onPageSizeChange?: (newPageSize: number) => void;
  pageSizeOptions?: number[];
  itemLabel?: string;
  className?: string;
}

export const Pagination: React.FC<PaginationProps> = ({
  currentPage,
  totalItems,
  pageSize,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions = [10, 25, 50, 100],
  itemLabel = "items",
  className = "",
}) => {
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  const safePage = Math.min(Math.max(1, currentPage), totalPages);

  const startItem = totalItems === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const endItem = Math.min(safePage * pageSize, totalItems);

  // Generate visible page numbers with smart ellipsis
  const getPageNumbers = (): (number | "ellipsis")[] => {
    if (totalPages <= 7) {
      return Array.from({ length: totalPages }, (_, i) => i + 1);
    }

    const pages: (number | "ellipsis")[] = [];

    if (safePage <= 4) {
      for (let i = 1; i <= 5; i++) pages.push(i);
      pages.push("ellipsis");
      pages.push(totalPages);
    } else if (safePage >= totalPages - 3) {
      pages.push(1);
      pages.push("ellipsis");
      for (let i = totalPages - 4; i <= totalPages; i++) pages.push(i);
    } else {
      pages.push(1);
      pages.push("ellipsis");
      pages.push(safePage - 1);
      pages.push(safePage);
      pages.push(safePage + 1);
      pages.push("ellipsis");
      pages.push(totalPages);
    }

    return pages;
  };

  if (totalItems === 0) {
    return null;
  }

  return (
    <div
      className={`eoc-pagination-bar ${className}`}
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        flexWrap: "wrap",
        gap: "12px",
        padding: "14px 18px",
        backgroundColor: "var(--bg-card)",
        borderTop: "1px solid var(--border-color)",
        borderRadius: "0 0 8px 8px",
        fontSize: "0.85rem",
      }}
    >
      {/* Left side: Range and total */}
      <div style={{ display: "flex", alignItems: "center", gap: "14px", flexWrap: "wrap" }}>
        <span style={{ color: "var(--text-muted)", fontSize: "0.82rem" }}>
          Showing <strong>{startItem}</strong>–<strong>{endItem}</strong> of{" "}
          <strong>{totalItems.toLocaleString()}</strong> {itemLabel}
        </span>

        {/* Page size dropdown */}
        {onPageSizeChange && (
          <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
            <span style={{ color: "var(--text-light)", fontSize: "0.78rem" }}>Per page:</span>
            <select
              className="eoc-select"
              style={{
                padding: "3px 8px",
                fontSize: "0.78rem",
                height: "28px",
                borderRadius: "4px",
                borderColor: "var(--border-color)",
                backgroundColor: "var(--bg-input)",
                color: "var(--text-main)",
                cursor: "pointer",
              }}
              value={pageSize}
              onChange={(e) => {
                const newSize = Number(e.target.value);
                onPageSizeChange(newSize);
                onPageChange(1);
              }}
            >
              {pageSizeOptions.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Right side: Page navigation */}
      <div style={{ display: "flex", alignItems: "center", gap: "4px" }}>
        {/* First page */}
        <button
          type="button"
          className="btn btn-dark btn-sm"
          style={{
            padding: "4px 8px",
            height: "28px",
            minWidth: "28px",
            opacity: safePage === 1 ? 0.35 : 1,
            cursor: safePage === 1 ? "not-allowed" : "pointer",
          }}
          disabled={safePage === 1}
          onClick={() => onPageChange(1)}
          title="First Page"
        >
          <ChevronsLeft size={14} />
        </button>

        {/* Previous page */}
        <button
          type="button"
          className="btn btn-dark btn-sm"
          style={{
            padding: "4px 8px",
            height: "28px",
            minWidth: "28px",
            opacity: safePage === 1 ? 0.35 : 1,
            cursor: safePage === 1 ? "not-allowed" : "pointer",
          }}
          disabled={safePage === 1}
          onClick={() => onPageChange(safePage - 1)}
          title="Previous Page"
        >
          <ChevronLeft size={14} />
        </button>

        {/* Page numbers */}
        {getPageNumbers().map((p, idx) => {
          if (p === "ellipsis") {
            return (
              <span
                key={`ellipsis-${idx}`}
                style={{
                  padding: "0 6px",
                  color: "var(--text-light)",
                  userSelect: "none",
                  fontSize: "0.85rem",
                }}
              >
                …
              </span>
            );
          }

          const isActive = p === safePage;
          return (
            <button
              key={p}
              type="button"
              className={`btn btn-sm ${isActive ? "btn-primary" : "btn-dark"}`}
              style={{
                height: "28px",
                minWidth: "28px",
                padding: "2px 8px",
                fontSize: "0.78rem",
                fontWeight: isActive ? 700 : 500,
                backgroundColor: isActive ? "var(--color-primary)" : "transparent",
                color: isActive ? "#ffffff" : "var(--text-main)",
                border: isActive ? "none" : "1px solid var(--border-color)",
                borderRadius: "4px",
                cursor: "pointer",
              }}
              onClick={() => onPageChange(p)}
            >
              {p}
            </button>
          );
        })}

        {/* Next page */}
        <button
          type="button"
          className="btn btn-dark btn-sm"
          style={{
            padding: "4px 8px",
            height: "28px",
            minWidth: "28px",
            opacity: safePage === totalPages ? 0.35 : 1,
            cursor: safePage === totalPages ? "not-allowed" : "pointer",
          }}
          disabled={safePage === totalPages}
          onClick={() => onPageChange(safePage + 1)}
          title="Next Page"
        >
          <ChevronRight size={14} />
        </button>

        {/* Last page */}
        <button
          type="button"
          className="btn btn-dark btn-sm"
          style={{
            padding: "4px 8px",
            height: "28px",
            minWidth: "28px",
            opacity: safePage === totalPages ? 0.35 : 1,
            cursor: safePage === totalPages ? "not-allowed" : "pointer",
          }}
          disabled={safePage === totalPages}
          onClick={() => onPageChange(totalPages)}
          title="Last Page"
        >
          <ChevronsRight size={14} />
        </button>
      </div>
    </div>
  );
};
