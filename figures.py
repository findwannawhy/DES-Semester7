"""Построение рисунков 1–7 по данным электронного приложения."""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle


def read_rows(csv_path):
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def diagram(h):
    fig, ax = plt.subplots(figsize=(7, h))
    fig.subplots_adjust(left=0, bottom=0, right=1, top=1)
    ax.set(xlim=(0, 14), ylim=(0, 2*h))
    ax.axis("off")
    return fig, ax

def box(ax, x, y, w, h, text, shape="rect", fs=10, weight="normal"):
    if shape == "diamond":
        patch = Polygon([(x-w/2,y),(x,y+h/2),(x+w/2,y),(x,y-h/2)])
    elif shape == "round":
        patch = FancyBboxPatch((x-w/2,y-h/2),w,h,boxstyle="round,pad=0,rounding_size=0.25")
    else:
        patch = Rectangle((x-w/2,y-h/2),w,h)
    patch.set(facecolor="white",edgecolor="black",linewidth=1.1,zorder=2)
    ax.add_patch(patch)
    ax.text(x,y,text,ha="center",va="center",fontsize=fs,weight=weight,zorder=3)

def arrow(ax, a, b, label="", loc=None, dashed=False, both=False):
    ax.add_patch(FancyArrowPatch(a,b,arrowstyle="<->" if both else "-|>",mutation_scale=10,
                                 color="black", linewidth=1.0, shrinkA=0,shrinkB=0,
                                 linestyle="--" if dashed else "-",zorder=1))
    if label:
        x, y = loc or ((a[0]+b[0])/2,(a[1]+b[1])/2+0.19)
        ax.text(x,y,label,fontsize=8.8,ha="center",va="center",
                bbox={"facecolor":"white","edgecolor":"none","pad":0.8},zorder=3)

def save(fig, output_dir, name):
    fig.savefig(output_dir / f"{name}.png", dpi=280, facecolor="white")
    plt.close(fig)


def topology(output_dir):
    fig, ax = diagram(3.7)
    sources = ((2.7, "A1"), (7, "A2"), (11.3, "B1"))
    box(ax, 7, 5.03, 10.4, 0.91, "Логический балансировщик")
    for x, zone in sources:
        box(ax, x, 6.72, 3.2, 0.91, f"Источник {zone}")
        arrow(ax, (x, 6.26), (x, 5.49))
    ax.text(9.15, 5.87, "запрос и зона источника", ha="center", va="center", fontsize=8.8)
    ax.add_patch(Rectangle((.32,1.08),8.64,2.75,fill=False,linestyle="--",linewidth=1))
    ax.add_patch(Rectangle((9.22,1.08),4.45,2.75,fill=False,linestyle="--",linewidth=1))
    ax.text(.57,3.50,"Регион A",weight="bold",fontsize=10)
    ax.text(13.45, 3.50, "Регион B", ha="right", weight="bold", fontsize=10)
    for x, zone, one, two in [(2.48,"A1","A1.1","A1.2"),(6.76,"A2","A2.1","A2.2"),(11.44,"B1","B1.1","B1.2")]:
        box(ax,x,2.0,3.70,1.93,"")
        ax.text(x,2.50,"Зона "+zone,ha="center",va="center",weight="bold")
        box(ax,x-.85,1.66,1.35,.55,one,fs=9)
        box(ax,x+.85,1.66,1.35,.55,two,fs=9)
        arrow(ax,(7,4.57),(x,2.97))
    ax.text(7,.50,"Каждый экземпляр содержит 4 канала и собственную очередь FIFO",ha="center",fontsize=9)
    save(fig, output_dir, "topology")


def components(output_dir):
    fig, ax = diagram(4.6)
    for x,y,t in [(3,8.2,"«component»\nГенератор потока"),(10.75,8.2,"«component»\nМонитор доступности"),
                  (3,5.45,"«component»\nБалансировщик"),(10.75,5.45,"«component»\nРеестр экземпляров"),
                  (3,2.62,"«component»\nЭкземпляры сервиса"),(10.75,2.62,"«component»\nСборщик статистики")]:
        box(ax,x,y,5,1.28,t)
    arrow(ax,(3,7.56),(3,6.09),"поток",(3.59,6.83))
    arrow(ax,(10.75,7.56),(10.75,6.09),"снимок",(11.5,6.83))
    arrow(ax,(5.5,5.45),(8.25,5.45),"чтение",(6.87,5.72),dashed=True)
    arrow(ax,(3,4.81),(3,3.26),"назначение",(4.04,4.02))
    arrow(ax,(5.5,2.62),(8.25,2.62),"исходы",(6.87,2.89))
    arrow(ax,(4.9,4.81),(9.05,3.26),"отказы в приёме",(7.12,4.13),dashed=True)
    box(ax,7,.58,6.8,.70,"Календарь управляет порядком событий",fs=9.4)
    save(fig, output_dir, "components")


def states(output_dir):
    fig, ax = diagram(3.55)
    for x,y,label,w in [(2,6.1,"Балансировщик",2.85),(7,6.1,"Прямая сеть",3.4),(12,6.1,"Очередь FIFO",3.0),
                        (7,3.8,"Обслуживание",3.4),(7,1.8,"Обратная сеть",3.4),(12,1.8,"Успех",3.0),
                        (2,3.8,"Отказ в приёме",3.0)]:
        box(ax,x,y,w,.90,label,"round")
    arrow(ax,(3.43,6.1),(5.3,6.1),"назначение",(4.35,6.43))
    arrow(ax,(8.7,6.1),(10.5,6.1),"все заняты",(9.55,6.43))
    arrow(ax,(7,5.65),(7,4.25),"есть канал",(7.99,4.97))
    arrow(ax,(11,5.65),(8.7,4.10),"канал свободен",(11.0,4.7))
    arrow(ax,(7,3.35),(7,2.25),"ответ готов",(8.05,2.78))
    arrow(ax,(8.7,1.8),(10.5,1.8),"доставка",(9.60,2.11))
    arrow(ax,(2,5.65),(2,4.25),"нет места",(2.91,4.97))
    ax.text(7,.55,"Дедлайн завершает любой из четырёх промежуточных этапов.\nОтказ экземпляра прерывает прямую сеть, очередь или обслуживание.",
            ha="center",va="center",fontsize=9)
    save(fig, output_dir, "states")


def algorithm(output_dir):
    fig, ax = diagram(4.95)
    for x,y,w,h,label,k in [(6,9.35,4,.66,"Начало прогона","round"),
                             (6,8.22,6.1,.75,"Подготовить поток и начальные события","rect"),
                             (6,6.75,5.8,1.38,"Календарь пуст?","diamond"),
                             (11.2,6.75,3.4,.82,"Вычислить показатели","rect"),
                             (11.2,5.12,2.6,.68,"Конец","round"),
                             (6,5.12,6.1,.80,"Извлечь ближайшее событие","rect"),
                             (6,3.63,5.8,1.32,"Событие актуально?","diamond"),
                             (6,1.79,6.1,.86,"Изменить состояние, добавить события","rect")]:
        box(ax,x,y,w,h,label,k,fs=9.5)
    arrow(ax,(6,9.02),(6,8.60))
    arrow(ax,(6,7.845),(6,7.44))
    arrow(ax,(8.9,6.75),(9.5,6.75),"да",(9.20,7.03))
    arrow(ax,(11.2,6.34),(11.2,5.46))
    arrow(ax,(6,6.06),(6,5.52),"нет",(6.45,5.80))
    arrow(ax,(6,4.72),(6,4.29))
    arrow(ax,(6,2.97),(6,2.22),"да",(6.42,2.57))
    ax.plot([3.1,1.9,1.9],[3.63,3.63,6.75],color="black",linewidth=1)
    arrow(ax,(1.9,6.75),(3.1,6.75))
    ax.text(2.54,3.86,"нет",fontsize=9,ha="center")
    ax.plot([6,6,.55,.55,1.9],[1.36,.52,.52,6.75,6.75],color="black",linewidth=1)
    save(fig, output_dir, "algorithm")


def load(records, output_dir):
    style = [("global","Глобальная","o","-"),("strict","Строгая","s","--"),("threshold","Пороговая, q = 4","^","-.")]
    rates = [60,120,180,240,270,300,360]
    fig, axes = plt.subplots(2,1,figsize=(6.9,4.8),sharex=True,layout="constrained")
    for ax,key,factor,limit,label in [(axes[0],"pok",100,99,"Успех, %"),(axes[1],"p95",1,350,"p95, мс")]:
        ax.axhline(limit,color="#777777",linestyle=":",linewidth=1.3,label="Критерий")
        for policy,title,marker,line in style:
            ax.plot(rates,[float(records[f"base_{rate}_{policy}"][key])*factor for rate in rates],
                    color="black",ls=line,marker=marker,mfc="white",ms=4.7,lw=1.15,label=title)
        ax.set(ylabel=label)
        ax.grid(axis="y",color="#dedede",linewidth=.65)
    axes[0].legend(loc="lower left",frameon=False,ncol=2,fontsize=8.1)
    axes[1].set(xticks=rates,xlabel="Интенсивность, запросов/с")
    save(fig, output_dir, "load")


def threshold(records, output_dir):
    fig, ax = plt.subplots(figsize=(6.9,3.25),layout="constrained")
    for rate,marker,ls in [(180,"o","-"),(240,"s","--"),(270,"^","-.")]:
        r = [records[f"soft_{rate}_{q}" if q != 4 else f"base_{rate}_threshold"] for q in (0,2,4,8)]
        x = [100*float(item["remote"]) for item in r]
        y = [float(item["p95"]) for item in r]
        ax.plot(x,y,marker=marker,ls=ls,color="black",mfc="white",lw=1.1,label=f"{rate} запросов/с")
        for q,xi,yi in zip((0,2,4,8),x,y):
            ax.annotate(str(q),(xi,yi),xytext=(5,4),textcoords="offset points",fontsize=8.5)
    ax.axhline(350,color="#777777",ls=":",label="Предел p95")
    ax.set(xlabel="Межрегиональные назначения, %",ylabel="p95, мс",xlim=(-.5,26),ylim=(230,387))
    ax.grid(axis="y",color="#dedede",linewidth=.65)
    ax.legend(frameon=False,fontsize=8.1)
    save(fig, output_dir, "threshold")


def outage(profiles, output_dir):
    fig, axes = plt.subplots(2,1,figsize=(6.9,4.5),sharex=True,layout="constrained")
    for ax in axes:
        ax.axvspan(60,90,facecolor="#efefef",edgecolor="none")
        ax.grid(axis="y",color="#dedede",linewidth=.65)
    for rate,ls in [(180,"-"),(270,"--")]:
        profile = [r for r in profiles if r["scenario"] == f"fail_{rate}_threshold" and 50<=int(r["second"])<=104]
        t = [int(r["second"]) for r in profile]
        axes[0].plot(t,[100*float(r["pok"]) for r in profile],ls=ls,color="black",label=f"{rate} запросов/с")
        axes[1].plot(t,[float(r["queue_A2"])+float(r["queue_B1"]) for r in profile],ls=ls,color="black")
    axes[0].axhline(99,color="#777777",ls=":",lw=1.1)
    axes[0].set(ylabel="Успех, %",ylim=(65,101))
    axes[0].legend(frameon=False,fontsize=8,loc="lower right")
    axes[1].set(ylabel="Очередь A2 + B1, заявок",xlabel="Модельное время, с",xlim=(50,104))
    save(fig, output_dir, "outage")

def main():
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results", type=Path, default=root / "results",
        help="Каталог с файлами summary.csv и seconds_mean.csv.",
    )
    parser.add_argument(
        "--output", type=Path, default=root / "figures",
        help="Каталог для сохранения PNG.",
    )
    args = parser.parse_args()
    records = {row["scenario"]: row for row in read_rows(args.results / "summary.csv")}
    profiles = read_rows(args.results / "seconds_mean.csv")
    args.output.mkdir(parents=True, exist_ok=True)

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "savefig.facecolor": "white",
        "figure.facecolor": "white",
    })
    topology(args.output)
    components(args.output)
    states(args.output)
    algorithm(args.output)
    load(records, args.output)
    threshold(records, args.output)
    outage(profiles, args.output)
    print(f"Рисунки сохранены в {args.output.resolve()}")


if __name__ == "__main__":
    main()
