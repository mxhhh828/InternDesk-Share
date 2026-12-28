"""重写范围限于投递清单当前筛选结果。"""

import tkinter as tk
from tkinter import messagebox, ttk

import redraft
from desk import describe


def show(app, btn, line, box, table, size):
    ids = list(app.jobs.get_children())
    w = tk.Toplevel(app.w)
    w.title("批量重写  |  核对更改")
    size(w, 1040, 730)
    p = ttk.Frame(w, padding=13)
    p.pack(fill="both", expand=True)
    ttk.Label(
        p,
        text="范围为当前筛选结果。只按已保存的资料重写，跳过人工改过、已投、地址或截止日期发生变化的记录。",
        wraplength=910,
    ).pack(anchor="w")
    ttk.Label(
        p,
        text="预览不会暂停投递。需要先停发时，请先在主界面点“暂停投递”。已保存的新稿一律转入待勘误。",
        foreground="#9d4b0f",
        wraplength=910,
    ).pack(anchor="w", pady=(0, 7))
    bottom = ttk.Frame(p)
    bottom.pack(side="bottom", fill="x", pady=(7, 0))
    label = ttk.Label(bottom, text="正在比对…")
    label.pack(side="left", padx=(0, 9))
    top = ttk.Frame(p, height=152)
    top.pack(fill="x")
    top.pack_propagate(False)
    tree = table(top, {"编号": 60, "原状态": 92, "岗位": 367, "将更新": 245})
    tree.configure(selectmode="extended")
    heads = line(p, "both", True)
    heads.columnconfigure(0, weight=1, uniform="halves")
    heads.columnconfigure(1, weight=1, uniform="halves")
    heads.rowconfigure(0, weight=1)
    outputs = []
    for idx, header in enumerate(("原稿", "新稿")):
        half = ttk.Frame(heads)
        half.grid(row=0, column=idx, sticky="nsew", padx=5)
        ttk.Label(half, text=header, foreground="#075b53").pack(anchor="w")
        outputs.append(box(half, 8))
    cache = {}

    def display(*unused):
        sel = tree.focus() or next(iter(tree.selection()), "")
        if not sel or sel not in cache:
            return
        change = cache[sel]
        for out, j in zip(outputs, (change.before, change.after)):
            out.configure(state="normal")
            out.delete("1.0", "end")
            out.insert(
                "end",
                "收件人  "
                + j["addr"]
                + "\n标题  "
                + j["subject"]
                + "\n附件  "
                + j["filename"]
                + "\n\n"
                + j["body"],
            )
            out.configure(state="disabled")
        label.configure(text=f"可重写 {len(cache)} 份，已选 {len(tree.selection())} 份")

    tree.bind("<<TreeviewSelect>>", display)

    def commit():
        selected = [cache[x] for x in tree.selection()]
        if not selected:
            return
        if not messagebox.askyesno(
            "保存重写结果",
            f"要替换选中的 {len(selected)} 份未手改草稿吗？新版本将停留在待勘误，需核对后再加入待发。",
            parent=w,
        ):
            return
        try:
            redraft.apply(app.d, selected)
        except Exception as exc:
            messagebox.showerror("未保存", describe(exc), parent=w)
            return
        w.destroy()
        app.refresh()

    def choose_all():
        tree.selection_set(tree.get_children())
        display()

    choose = btn(bottom, "全选可重写项", choose_all)
    save = btn(bottom, "保存所选为待勘误", commit, "Go.TButton")
    btn(bottom, "取消", w.destroy)
    for item in (choose, save):
        item.configure(state="disabled")
    proposals = redraft.preview(app.d, ids)
    progress = 0
    timer = None

    def load():
        nonlocal progress, timer
        timer = None
        try:
            for _ in range(8):
                candidate = next(proposals)
                progress += 1
                if candidate:
                    j = candidate.before
                    uid = str(j["id"])
                    cache[uid] = candidate
                    tree.insert(
                        "",
                        "end",
                        iid=uid,
                        values=(
                            uid,
                            j["state"],
                            j["role"],
                            "、".join(candidate.changed),
                        ),
                    )
            label.configure(text=f"已比对 {progress} / {len(ids)} 份")
            timer = w.after(1, load)
        except StopIteration:
            if not cache:
                label.configure(text="筛选范围内没有需要更新的未手改草稿。")
                return
            first = next(iter(cache))
            tree.focus(first)
            tree.selection_set(first)
            for item in (choose, save):
                item.configure(state="normal")
            display()
        except Exception as exc:
            label.configure(text="比对异常，未改动旧稿。")
            messagebox.showerror("无法预览", describe(exc), parent=w)

    def stop(e):
        if e.widget == w and timer:
            w.after_cancel(timer)

    w.bind("<Destroy>", stop, add="+")
    load()
