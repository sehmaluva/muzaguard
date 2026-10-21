import React, { useEffect } from "react";
import { X } from "lucide-react";

interface ImageLightboxModalProps {
  isOpen: boolean;
  onClose: () => void;
  imageUrl: string;
  caption?: string;
  title?: string;
  meta?: string;
}

export const ImageLightboxModal: React.FC<ImageLightboxModalProps> = ({
  isOpen,
  onClose,
  imageUrl,
  caption,
  title,
  meta,
}) => {
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    if (isOpen) {
      window.addEventListener("keydown", handleKeyDown);
    }
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div className="lightbox-backdrop" onClick={onClose} role="dialog" aria-modal="true">
      <div className="lightbox-dialog" onClick={(e) => e.stopPropagation()}>
        <button
          type="button"
          className="lightbox-close-btn"
          onClick={onClose}
          aria-label="Close photo preview"
        >
          <X size={20} />
        </button>
        <div className="lightbox-image-wrap">
          <img src={imageUrl} alt={caption || "Field photo report"} />
        </div>
        {(title || caption || meta) ? (
          <div className="lightbox-footer">
            {title ? <h4>{title}</h4> : null}
            {caption ? <p className="lightbox-caption">{caption}</p> : null}
            {meta ? <span className="lightbox-meta">{meta}</span> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
};
