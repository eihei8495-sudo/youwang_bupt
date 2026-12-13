import numpy as np
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

# Configure Chinese font on Windows
plt.rcParams['font.sans-serif'] = ['SimSun', 'Microsoft YaHei', 'SimHei']
plt.rcParams['axes.unicode_minus'] = False

# Measured data from Table 2 (Malus's Law)
phi_deg = np.array([90, 80, 70, 60, 50, 40, 30, 20, 10, 0], dtype=float)
I_mW = np.array([0.000, 0.021, 0.051, 0.130, 0.223, 0.336, 0.455, 0.522, 0.575, 0.595])

cos2_phi = np.cos(np.deg2rad(phi_deg)) ** 2

# Linear regression: I = k * cos^2(phi) + b
k, b = np.polyfit(cos2_phi, I_mW, 1)
I_fit_pts = k * cos2_phi + b
ss_res = np.sum((I_mW - I_fit_pts) ** 2)
ss_tot = np.sum((I_mW - np.mean(I_mW)) ** 2)
r2 = 1.0 - ss_res / ss_tot
r = np.corrcoef(cos2_phi, I_mW)[0, 1]

# Print summary table for verification
print(f"Linear fit: I = {k:.4f} * cos^2(phi) + ({b:.4f})")
print(f"r = {r:.5f}, R^2 = {r2:.5f}")
print("\nphi(deg) | cos^2(phi) | I(mW) | I_fit(mW) | residual")
for p, c2, y, yf in zip(phi_deg, cos2_phi, I_mW, I_fit_pts):
    print(f"{int(p):8d} | {c2:10.4f} | {y:5.3f} | {yf:9.4f} | {y - yf:+.4f}")

# Create figure
fig, ax = plt.subplots(figsize=(8.0, 5.8), dpi=300, facecolor='white')
ax.set_facecolor('white')

# Coordinate grid (major solid/dashed + minor dotted, standard lab graph style)
ax.xaxis.set_major_locator(MultipleLocator(0.1))
ax.xaxis.set_minor_locator(MultipleLocator(0.02))
ax.yaxis.set_major_locator(MultipleLocator(0.1))
ax.yaxis.set_minor_locator(MultipleLocator(0.02))

ax.grid(which='major', color='#aaaaaa', linestyle='-', linewidth=0.7, alpha=0.8, zorder=1)
ax.grid(which='minor', color='#cccccc', linestyle=':', linewidth=0.5, alpha=0.7, zorder=1)

# Plot fitted line and measured data points
x_line = np.linspace(0, 1.0, 200)
y_line = k * x_line + b

ax.plot(x_line, y_line, color='#d6362c', linewidth=2.0, linestyle='-',
        label='线性拟合直线', zorder=3)
ax.plot(cos2_phi, I_mW, color='#1f5aa6', marker='o', markersize=6.5,
        linestyle='None', markerfacecolor='white', markeredgewidth=1.6,
        label='实验测量点', zorder=4)

# Axes limits and labels
ax.set_xlim(-0.02, 1.04)
ax.set_ylim(-0.02, 0.65)
ax.set_xlabel(r'$\cos^2\phi$', fontsize=13, labelpad=8)
ax.set_ylabel(r'光强 $I\ (\mathrm{mW})$', fontsize=13, labelpad=8)
ax.set_title(r'线偏振光光强 $I$ 与 $\cos^2\phi$ 的关系图（验证马吕斯定律）',
             fontsize=14.5, pad=14, color='#111111')

ax.tick_params(which='both', direction='in', top=True, right=True, labelsize=10.5)
for spine in ax.spines.values():
    spine.set_color('#222222')
    spine.set_linewidth(1.0)

# Fit equation & R^2 box
sign = '+' if b >= 0 else '-'
fit_text = (
    f'线性拟合方程：\n'
    f'$I = {k:.4f}\\cos^2\\phi {sign} {abs(b):.4f}$\n'
    f'相关系数 $r = {r:.4f}$\n'
    f'决定系数 $R^2 = {r2:.4f}$'
)
ax.text(0.04, 0.72, fit_text, transform=ax.transAxes, fontsize=11,
        verticalalignment='top', color='#111111',
        bbox=dict(boxstyle='round,pad=0.5', facecolor='white', edgecolor='#888888', alpha=0.95),
        zorder=5)

ax.legend(loc='lower right', frameon=True, facecolor='white', edgecolor='#888888',
          fontsize=11, borderpad=0.5)

plt.tight_layout()
plt.savefig(r'e:\雏雁\malus_law.png', dpi=300, bbox_inches='tight', facecolor='white')
plt.savefig(r'e:\雏雁\malus_law.pdf', bbox_inches='tight', facecolor='white')
print('\nSaved malus_law.png and malus_law.pdf successfully!')
