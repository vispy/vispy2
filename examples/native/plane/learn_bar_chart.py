"""Compare categories with bars and error bars

Give each bar a position, a height and, optionally, its own color. Tick labels turn the
numeric positions into category names. Error bars are a separate visual that shows the
uncertainty of each measurement, with a cap size in pixels.
"""

import vispy2 as vp

habitats = ["Forest", "Meadow", "Wetland", "Coast", "Desert"]
species = [46, 61, 74, 38, 17]
uncertainty = [5, 4, 7, 4, 3]
colors = [
    [82, 88, 214, 255],
    [40, 138, 178, 255],
    [28, 172, 130, 255],
    [242, 182, 66, 255],
    [242, 102, 80, 255],
]

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -1000, 1000, color=[252, 248, 238, 255])
axes.bar(range(5), species, width=0.68, color=colors)
axes.errorbar(range(5), species, uncertainty, capsize=6, width=2, color=[34, 38, 66, 255])
axes.set_xlim(-0.6, 4.6)
axes.set_ylim(0, 90)
axes.set_xticks(range(5), habitats)
axes.set_ylabel("Number of species")
axes.set_title("Wetlands host the most species")

plot.show()
