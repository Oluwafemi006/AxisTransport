"use client";

import { Seat } from "@/lib/types";
import { SteeringWheelIcon } from "./icons";
import { groupSeatsYutong } from "@/lib/portal-rules";

export interface BusSeatMapProps {
  seats: Seat[];
  selectedSeatIds: number[];
  onToggleSeat: (seat: Seat) => void;
  maxSeats?: number;
  disabled?: boolean;
}

export function BusSeatMap({
  seats,
  selectedSeatIds,
  onToggleSeat,
  maxSeats = 8,
  disabled = false,
}: BusSeatMapProps) {
  const rows = groupSeatsYutong(seats);

  return (
    <div className="bus-layout-container" style={{ marginTop: "20px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" }}>
        <label style={{ margin: 0, fontWeight: 700 }}>Plan des sièges (choix facultatif)</label>
        <span style={{ fontSize: "12px", color: "var(--mute)" }}>
          {selectedSeatIds.length > 0
            ? `${selectedSeatIds.length} place${selectedSeatIds.length > 1 ? "s" : ""} choisie${selectedSeatIds.length > 1 ? "s" : ""} (max. ${maxSeats})`
            : `Facultatif : choisissez jusqu’à ${maxSeats} places ou laissez l’attribution automatique`}
        </span>
      </div>

      <div
        style={{
          border: "2px solid var(--line)",
          borderRadius: "16px",
          padding: "16px",
          background: "#fff",
          maxWidth: "460px",
          margin: "0 auto",
        }}
      >
        {/* Avant du bus */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            padding: "8px 12px",
            background: "var(--tint)",
            borderRadius: "10px",
            color: "var(--navy)",
            fontSize: "12px",
            fontWeight: 700,
            letterSpacing: "0.05em",
            marginBottom: "16px",
          }}
        >
          <span>AVANT DU CAR</span>
          <span style={{ fontSize: "16px", display: "inline-flex", alignItems: "center", gap: "6px" }}><SteeringWheelIcon size={18} /> CHAUFFEUR</span>
        </div>

        {/* Grille des rangées Yutong : 2 sièges | allée | 2 sièges */}
        <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
          {rows.map((row) => (
            <div
              key={row.rowNumber}
              style={{
                display: "grid",
                gridTemplateColumns: "1fr 1fr 32px 1fr 1fr",
                gap: "8px",
                alignItems: "center",
              }}
            >
              {/* 2 Sièges Gauche */}
              {row.left.map((seat) => renderSeatButton(seat))}
              {row.left.length < 2 &&
                Array.from({ length: 2 - row.left.length }).map((_, i) => (
                  <div key={`empty-left-${i}`} style={{ aspectRatio: "1/1" }} />
                ))}

              {/* Allée Centrale */}
              {row.aisleExtra ? (
                renderSeatButton(row.aisleExtra)
              ) : (
                <div
                  style={{
                    height: "100%",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    color: "var(--line)",
                    fontSize: "10px",
                    userSelect: "none",
                  }}
                  title="Allée centrale"
                >
                  ·
                </div>
              )}

              {/* 2 Sièges Droite */}
              {row.right.map((seat) => renderSeatButton(seat))}
              {row.right.length < 2 &&
                Array.from({ length: 2 - row.right.length }).map((_, i) => (
                  <div key={`empty-right-${i}`} style={{ aspectRatio: "1/1" }} />
                ))}
            </div>
          ))}
        </div>

        {/* Légende du plan */}
        <div
          style={{
            display: "flex",
            justifyContent: "center",
            gap: "16px",
            marginTop: "16px",
            paddingTop: "12px",
            borderTop: "1px solid var(--line)",
            fontSize: "12px",
            color: "var(--mute)",
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
            <span
              style={{
                width: "14px",
                height: "14px",
                background: "#fff",
                border: "1px solid var(--line)",
                borderRadius: "4px",
                display: "inline-block",
              }}
            />
            <span>Libre</span>
          </div>
          {seats.some((seat) => seat.agency_reserved) && (
            <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
              <span style={{ width: "14px", height: "14px", background: "#fff", border: "2px dashed var(--blue)", borderRadius: "4px", display: "inline-block" }} />
              <span>Place de l’agence, libre</span>
            </div>
          )}
          <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
            <span
              style={{
                width: "14px",
                height: "14px",
                background: "var(--blue)",
                borderRadius: "4px",
                display: "inline-block",
              }}
            />
            <span>Sélectionné</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
            <span
              style={{
                width: "14px",
                height: "14px",
                background: "#FEF3C7",
                border: "1px solid #D97706",
                borderRadius: "4px",
                display: "inline-block",
              }}
            />
            <span>Retenu</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
            <span
              style={{
                width: "14px",
                height: "14px",
                background: "#FEE2E2",
                border: "1px solid #DC2626",
                borderRadius: "4px",
                display: "inline-block",
              }}
            />
            <span>Occupé</span>
          </div>
        </div>
      </div>
    </div>
  );

  function renderSeatButton(seat: Seat) {
    const free = seat.status === "AVAILABLE";
    const held = seat.status === "HELD";
    const chosen = selectedSeatIds.includes(seat.id);
    const canSelect = free && (chosen || selectedSeatIds.length < maxSeats);

    return (
      <button
        type="button"
        key={seat.id}
        disabled={disabled || !free || (!chosen && selectedSeatIds.length >= maxSeats)}
        onClick={() => onToggleSeat(seat)}
        title={
          chosen
            ? `Siège ${seat.number} sélectionné`
            : free
            ? `Siège ${seat.number} — ${seat.agency_reserved ? "Place de l’agence, libre" : "Libre"}`
            : held
            ? `Siège ${seat.number} — Retenu (paiement en cours)`
            : `Siège ${seat.number} — Occupé`
        }
        aria-pressed={chosen}
        style={{
          aspectRatio: "1/1",
          borderRadius: "8px",
          fontWeight: 700,
          fontSize: "13px",
          border: chosen
            ? "2px solid var(--blue)"
            : held
            ? "1px solid #D97706"
            : free
            ? (seat.agency_reserved ? "2px dashed var(--blue)" : "1px solid var(--line)")
            : "1px solid #DC2626", // occupé : rouge, pour ne pas le confondre avec une place libre
          background: chosen
            ? "var(--blue)"
            : free
            ? "#fff"
            : held
            ? "#FEF3C7"
            : "#FEE2E2",
          color: chosen
            ? "#fff"
            : free
            ? "var(--ink)"
            : held
            ? "#92400E"
            : "#B91C1C",
          cursor: !free ? "not-allowed" : canSelect ? "pointer" : "not-allowed",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transition: "all 0.15s ease",
          boxShadow: chosen ? "0 2px 6px rgba(47, 111, 237, 0.3)" : "none",
        }}
      >
        {seat.number}
      </button>
    );
  }
}
