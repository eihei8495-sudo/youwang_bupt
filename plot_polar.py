import numpy as np
import matplotlib.pyplot as plt
from scipy.interpolate import PchipInterpolator

# Configure Chinese font on Windows
plt.rcParams['font.sans-serif'] = ['SimSun', 'Microsoft YaHei', 'SimHei']
plt.rcParams['axes.unicode_minus'] = False

# Measured data (analyzer angle alpha in degrees: 0 to 350, step 10)
angles_deg = np.arange(0, 360, 10)

I_0 = np.array([
    0.535, 0.504, 0.464, 0.380, 0.313, 0.227,
    0.138, 0.057, 0.012, 0.000, 0.022, 0.077,
    0.158, 0.250, 0.335, 0.437, 0.503, 0.544,
    0.555, 0.537, 0.494, 0.423, 0.330, 0.246,
    0.147, 0.074, 0.021, 0.000, 0.020, 0.068,
    0.134, 0.228, 0.322, 0.416, 0.481, 0.539
])

I_20 = np.array([
    0.460, 0.463, 0.472, 0.440, 0.414, 0.359,
    0.269, 0.197, 0.135, 0.079, 0.051, 0.054,
    0.086, 0.130, 0.205, 0.288, 0.359, 0.416,
    0.474, 0.503, 0.508, 0.485, 0.438, 0.357,
    0.285, 0.213, 0.133, 0.081, 0.053, 0.049,
    0.074, 0.128, 0.200, 0.281, 0.350, 0.417
])

I_45 = np.array([
    0.298, 0.285, 0.287, 0.280, 0.283, 0.279,
    0.273, 0.257, 0.252, 0.250, 0.250, 0.254,
    0.260, 0.271, 0.285, 0.294, 0.302, 0.306,
    0.309, 0.309, 0.307, 0.300, 0.291, 0.279,
    0.270, 0.263, 0.255, 0.253, 0.256, 0.256,
    0.265, 0.274, 0.282, 0.290, 0.296, 0.302
])


def periodic_smooth(deg, values, num_points=721):
    """Shape-preserving periodic interpolation (no negative undershoot)."""
    # Pad 3 points on each side for periodic continuity
    deg_ext = np.concatenate([deg[-3:] - 360, deg, deg[:3] + 360])
    val_ext = np.concatenate([values[-3:], values, values[:3]])
    interp = PchipInterpolator(deg_ext, val_ext)
    deg_fine = np.linspace(0, 360, num_points)
    val_fine = np.clip(interp(deg_fine), 0.0, None)
    return np.deg2rad(deg_fine), val_fine


# Create figure matching the polar coordinate paper style of Image 1
fig = plt.figure(figsize=(8.2, 8.8), dpi=300, facecolor='white')
ax = fig.add_subplot(111, projection='polar')
ax.set_facecolor('white')

# Orientation: 0 deg at bottom (South), counter-clockwise (exact match to Image 1)
ax.set_theta_zero_location('S')
ax.set_theta_direction(1)

# Radial range: 0 to 0.6 (major solid circles every 0.1, 5 subdivisions = 0.02 dotted)
rmax = 0.6
ax.set_ylim(0, rmax)

# Disable default grid to draw exact polar paper style grid
ax.grid(False)

# Draw minor concentric dotted circles (every 0.02, excluding major multiples of 0.1)
theta_circle = np.linspace(0, 2 * np.pi, 720)
for r_idx in range(1, 30):
    r_val = r_idx * 0.02
    if r_idx % 5 == 0:
        # Major solid concentric circle
        ax.plot(theta_circle, np.full_like(theta_circle, r_val),
                color='#333333', linewidth=0.85, linestyle='-', zorder=1)
    else:
        # Minor dotted concentric circle
        ax.plot(theta_circle, np.full_like(theta_circle, r_val),
                color='#888888', linewidth=0.55, linestyle=(0, (1.2, 2.2)), zorder=1)

# Draw radial angle lines: major solid every 30 deg, minor dotted every 10 deg
for deg in range(0, 360, 10):
    rad = np.deg2rad(deg)
    if deg % 30 == 0:
        ax.plot([rad, rad], [0, rmax], color='#333333', linewidth=0.85, linestyle='-', zorder=1)
    else:
        ax.plot([rad, rad], [0, rmax], color='#888888', linewidth=0.55, linestyle=(0, (1.2, 2.2)), zorder=1)

# Outer border ring
ax.spines['polar'].set_color('#222222')
ax.spines['polar'].set_linewidth(1.1)

# Angle ticks every 30 degrees (matching Image 1 labels)
major_angles = np.arange(0, 360, 30)
ax.set_xticks(np.deg2rad(major_angles))
ax.set_xticklabels([f'{a}°' for a in major_angles], fontsize=12, fontweight='medium', color='#111111')
ax.tick_params(axis='x', pad=10)

# Radial ticks at every 0.1 along 105 deg with subtle white background for legibility
ax.set_yticks([0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
ax.set_yticklabels(['0.1', '0.2', '0.3', '0.4', '0.5', '0.6'], fontsize=9.5, color='#222222')
ax.set_rlabel_position(105)
for lbl in ax.get_yticklabels():
    lbl.set_bbox(dict(facecolor='white', edgecolor='none', alpha=0.85, pad=1.2))
    lbl.set_zorder(6)

# Plot the 3 curves + measured data points
rad_meas = np.deg2rad(angles_deg)

datasets = [
    (I_0,  r'波片角度 $\varphi = 0^\circ$',  '#1f5aa6', 'o', 4.5, 2.0),
    (I_20, r'波片角度 $\varphi = 20^\circ$', '#d6362c', 's', 4.2, 2.0),
    (I_45, r'波片角度 $\varphi = 45^\circ$', '#1d8348', '^', 4.6, 2.0),
]

for values, label, color, marker, ms, lw in datasets:
    rad_fine, val_fine = periodic_smooth(angles_deg, values)
    ax.plot(rad_fine, val_fine, color=color, linewidth=lw, zorder=4)
    ax.plot(rad_meas, values, color=color, marker=marker, markersize=ms,
            linestyle='None', markerfacecolor='white', markeredgewidth=1.2,
            label=label, zorder=5)

# Custom legend handles showing both line and marker
from matplotlib.lines import Line2D
legend_handles = [
    Line2D([0], [0], color=color, lw=lw, marker=marker, markersize=ms + 1,
           markerfacecolor='white', markeredgewidth=1.2, label=label)
    for _, label, color, marker, ms, lw in datasets
]

ax.set_title('相对光强分布曲线', fontsize=17, fontweight='bold', pad=26, color='#111111')
ax.legend(handles=legend_handles, loc='upper center', bbox_to_anchor=(0.5, -0.07),
          ncol=3, frameon=True, edgecolor='#cccccc', facecolor='white',
          fontsize=11, handlelength=2.2, columnspacing=1.5)

plt.tight_layout()
plt.savefig(r'e:\雏雁\relative_intensity_polar.png', dpi=300, bbox_inches='tight', facecolor='white')
plt.savefig(r'e:\雏雁\relative_intensity_polar.pdf', bbox_inches='tight', facecolor='white')
print('Saved successfully!')
