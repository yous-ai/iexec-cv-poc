"""Generate the animated demo GIF used in the README.

The animation walks through the four steps of the privacy-preserving
inference flow and writes `assets/demo.gif`.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.animation import FuncAnimation, PillowWriter


OUT = Path(__file__).resolve().parent / "demo.gif"

# Layout — 6 boxes in a row representing the pipeline stages.
STAGES = [
    ("Hospital", "X-ray (cleartext)\n3.2 KB PNG", "#10b981"),
    ("DataProtector", "AES-256-GCM\nkey: 0x4f...e2", "#0ea5e9"),
    ("IPFS", "ciphertext\nQm1ca6...", "#6366f1"),
    ("iExec chain", "deal matched\norder 0xb237...", "#a855f7"),
    ("TEE enclave", "MRENCLAVE verified\nmodel forward pass", "#f59e0b"),
    ("Requester", "{ NORMAL: 0.747 }\n{ PNEUMONIA: 0.253 }", "#10b981"),
]

# Status messages per frame (one or more frames each).
SCRIPT = [
    # (active_stage_index, banner_text, frames)
    (0, "Hospital holds the X-ray. Cleartext lives ONLY here.", 8),
    (1, "Encrypting client-side. Key never leaves the hospital in clear.", 8),
    (2, "Ciphertext pinned to IPFS. Anyone can fetch — nobody can read.", 8),
    (3, "Order signed on-chain. iApp + dataset + requester paired.", 8),
    (4, "Worker boots TEE. SMS verifies attestation, releases key.", 10),
    (4, "Inside enclave: decrypt → CNN forward → softmax. Host sees nothing.", 10),
    (5, "Requester decrypts result. X-ray was never exposed.", 12),
]

FRAMES = sum(s[2] for s in SCRIPT)
FPS = 6


def _flatten_script():
    out = []
    for active_idx, msg, n in SCRIPT:
        for i in range(n):
            out.append((active_idx, msg, i, n))
    return out


SCRIPT_FRAMES = _flatten_script()


def main():
    fig, ax = plt.subplots(figsize=(11, 4.5))
    fig.patch.set_facecolor("#f8fafc")

    n = len(STAGES)
    box_w = 1.5
    box_h = 1.0
    gap = 0.3
    total_w = n * box_w + (n - 1) * gap
    x_start = -total_w / 2

    # Pre-compute box centers.
    centers = []
    for i in range(n):
        cx = x_start + i * (box_w + gap) + box_w / 2
        centers.append((cx, 0.0))

    def draw_static():
        ax.clear()
        ax.set_xlim(x_start - 0.4, x_start + total_w + 0.4)
        ax.set_ylim(-2.6, 2.6)
        ax.set_aspect("equal")
        ax.axis("off")

        # Title.
        ax.text(
            0,
            2.25,
            "Privacy-Preserving Computer Vision on iExec",
            ha="center",
            va="center",
            fontsize=14,
            fontweight="bold",
            color="#0f172a",
        )

        # Connecting line.
        ax.plot(
            [x_start, x_start + total_w],
            [0, 0],
            color="#cbd5e1",
            lw=1,
            zorder=0,
        )

    def render_frame(frame_idx):
        active_idx, msg, sub_i, sub_n = SCRIPT_FRAMES[frame_idx]
        draw_static()

        # Boxes.
        for i, (label, detail, color) in enumerate(STAGES):
            cx, cy = centers[i]
            if i < active_idx:
                fill = color
                alpha = 0.85
                edge = color
                lw = 1.2
            elif i == active_idx:
                # Pulsing on active.
                pulse = 0.5 + 0.5 * (sub_i / max(sub_n - 1, 1))
                fill = color
                alpha = 0.6 + 0.4 * pulse
                edge = "#0f172a"
                lw = 2.0
            else:
                fill = "#ffffff"
                alpha = 1.0
                edge = "#cbd5e1"
                lw = 1.0

            box = patches.FancyBboxPatch(
                (cx - box_w / 2, cy - box_h / 2),
                box_w,
                box_h,
                boxstyle="round,pad=0.02,rounding_size=0.08",
                linewidth=lw,
                edgecolor=edge,
                facecolor=fill,
                alpha=alpha if i <= active_idx else 1.0,
            )
            ax.add_patch(box)

            text_color = "white" if i <= active_idx else "#475569"
            ax.text(
                cx,
                cy + 0.18,
                label,
                ha="center",
                va="center",
                fontsize=9.5,
                fontweight="bold",
                color=text_color,
            )
            ax.text(
                cx,
                cy - 0.22,
                detail,
                ha="center",
                va="center",
                fontsize=7.5,
                color=text_color,
            )

        # Travelling token (the "data") between stages.
        if active_idx > 0:
            prev = centers[active_idx - 1]
            cur = centers[active_idx]
            t = sub_i / max(sub_n - 1, 1)
            tx = prev[0] + (cur[0] - prev[0]) * t
            ty = 0
            label = "ciphertext" if active_idx in (2, 3, 4) else (
                "key" if active_idx == 4 and sub_i < 4 else "result"
            )
            color = "#b45309" if "key" in label else (
                "#0ea5e9" if "ciphertext" in label else "#10b981"
            )
            ax.scatter([tx], [ty], s=80, c=color, zorder=3, edgecolors="white", linewidths=1.5)

        # Trust boundary callout when in enclave.
        if active_idx == 4:
            cx, cy = centers[4]
            ring = patches.FancyBboxPatch(
                (cx - box_w / 2 - 0.1, cy - box_h / 2 - 0.1),
                box_w + 0.2,
                box_h + 0.2,
                boxstyle="round,pad=0.02,rounding_size=0.1",
                linewidth=1.8,
                edgecolor="#b45309",
                facecolor="none",
                linestyle=(0, (4, 3)),
            )
            ax.add_patch(ring)
            ax.text(
                cx,
                cy + box_h / 2 + 0.32,
                "TRUST BOUNDARY",
                ha="center",
                va="center",
                fontsize=7,
                fontweight="bold",
                color="#92400e",
            )

        # Banner / narration line.
        ax.text(
            0,
            -1.7,
            msg,
            ha="center",
            va="center",
            fontsize=10.5,
            color="#0f172a",
        )

        # Step counter.
        ax.text(
            0,
            -2.25,
            f"step {min(active_idx + 1, n)} / {n}",
            ha="center",
            va="center",
            fontsize=8,
            color="#94a3b8",
            fontstyle="italic",
        )

    anim = FuncAnimation(fig, render_frame, frames=len(SCRIPT_FRAMES), interval=1000 / FPS)
    writer = PillowWriter(fps=FPS)
    anim.save(OUT, writer=writer, dpi=110)
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
