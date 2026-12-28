"""Hand-written bilingual controls. No labels are used by the embedding or analysis code."""

from __future__ import annotations

import json
from pathlib import Path

from .storage import atomic, component, digest, load_prompts

# Three narrowly varied mechanisms, then thirty different sources of revenue.
BASES = [
    (
        "为外地藏家代找断版地方志，按册收取寻书费，交书时从寻书费中扣回预付的寻书订金。",
        "locate out-of-print county histories for distant collectors, quoting a search fee per volume and crediting each search deposit against the final search fee upon delivery.",
    ),
    (
        "替附近旅馆布置客房短篇书架，按房收取轮换费，定期轮换书架内容，损耗另计入轮换账单。",
        "rotate short fiction on guestroom shelves for nearby inns, billing a monthly rotation fee per room and listing damaged copies separately on each rotation invoice.",
    ),
    (
        "给装帧学徒开设旧书修补实作课，按次收取修补课学费，提供散页样书供学徒练习修补书脊。",
        "teach apprentice binders to repair loose pages in practice copies, collecting tuition per repair workshop and supplying worn spines for a second repair exercise.",
    ),
]
MODIFIERS = [
    ("专门", "Specifically"),
    ("试着", "Experimentally"),
    ("可以", "Perhaps"),
    ("不妨", "Optionally"),
    ("只需", "Simply"),
    ("先", "Initially"),
    ("直接", "Directly"),
    ("主要", "Primarily"),
    ("定期", "Regularly"),
    ("逐步", "Gradually"),
]
DIVERSE = [
    (
        "替地方剧团按年代配齐舞台书柜里的道具，按演出周数结算租金。",
        "Rent period-accurate shelves of prop books to theatre companies, charging by the week of performance.",
    ),
    (
        "接收出版社淘汰的校样，邀请编辑买票来参加现场校对速度挑战。",
        "Invite editors to purchase tickets for a live proofreading contest using surplus galley proofs donated by publishers.",
    ),
    (
        "承包搬家公司的整屋藏书清点业务，按箱提供带估价的电子清单。",
        "Offer moving firms a box-by-box inventory service with estimated values for entire household libraries, billed per carton.",
    ),
    (
        "根据植物标本上的旧地名查找当年的地图，向园林设计院出售定位报告。",
        "Trace obsolete place names on botanical specimens through vintage maps and sell location reports to landscape designers.",
    ),
    (
        "与远洋货轮签订航次借阅合同，靠港时整箱交接不同语种的小说。",
        "Lease crates of multilingual novels to cargo vessels for individual voyages, exchanging selections at each port call.",
    ),
    (
        "向收藏硬币的顾客出租斜光放大设备，每刻钟计费并附旧币图录。",
        "Let numismatists hire raking lights and magnifiers in fifteen-minute slots with access to illustrated coin catalogues.",
    ),
    (
        "把散落在不同杂志的连载目录逐一补全，按篇向研究者售卖检索线索。",
        "Reconstruct serial publication indexes across scattered magazines and sell researchers a citation trail for each installment.",
    ),
    (
        "替邻里的家庭录制长辈朗读自家童书的声音，按成品分钟收钱。",
        "Record grandparents reading their own childhood stories aloud for relatives and invoice by the finished minute.",
    ),
    (
        "替旧家具商从装修年鉴里辨认木椅款式，提供附页码的有偿出处证明。",
        "Identify chair styles in decorating annuals for antique furniture dealers and charge for documented references including page numbers.",
    ),
    (
        "承接外语读书会的跨城拼单，统一采购同版教材后按人头收代办费。",
        "Consolidate intercity orders for matching editions of language textbooks on behalf of reading circles, adding a handling charge per participant.",
    ),
    (
        "为公寓住户保管当季用不到的大部头工具书，按书脊占用的厘米数月付。",
        "Store bulky reference volumes outside apartment dwellers’ busy season, pricing monthly storage by centimeters of spine width.",
    ),
    (
        "把缺卷套书登记到互补名册，凑成全套后向成交双方各收一笔佣金。",
        "Match owners of incomplete sets through a missing-volume registry and collect commissions from both parties when a set becomes complete.",
    ),
    (
        "给外籍住客寄送带方言注释的本地旧报，订户按季度支付选报费用。",
        "Mail historical newspapers with dialect annotations to newcomers from overseas who subscribe quarterly for the curated selection.",
    ),
    (
        "检查工程事务所的纸质标准是否已经换版，逐项列明替换版本并计费。",
        "Audit printed standards at engineering practices for superseded editions, quoting a fixed rate per replacement identified.",
    ),
    (
        "向拼图爱好者开放残缺图册的复原挑战，按报名队伍收参赛服务费。",
        "Run a timed reconstruction challenge with disordered atlas leaves, collecting entry fees from participating puzzle teams.",
    ),
    (
        "收集旧书夹页里无主的空白信纸，按纸张纤维分类卖给造纸工坊打样。",
        "Sort unmarked stationery found between donated pages by fiber composition and supply samples to experimental paper mills.",
    ),
    (
        "在社区集市设置课本版本核对摊位，向家长收小额费用检查页码差异。",
        "Check pagination differences between schoolbook printings at neighborhood fairs, asking parents for a small verification payment.",
    ),
    (
        "向合唱团提供老谱子的多声部页码对照服务，按排练曲目报价。",
        "Prepare page concordances across vocal parts in older scores for choirs and quote separately for each rehearsal piece.",
    ),
    (
        "给独立酒店编写可步行的作家故居路线，按前台领取地图的次数分成。",
        "Design walking routes around writers’ former homes for independent hotels and earn royalties on maps distributed at reception.",
    ),
    (
        "替个人作者联系愿意写试读反馈的读者，交付匿名读后记录后收撮合费。",
        "Recruit volunteer beta readers for independent authors and receive a matching fee upon delivery of anonymous feedback.",
    ),
    (
        "联合同城快递回收退回的图书包裹，依照品相分拣后按件收取处理费。",
        "Process undeliverable book parcels for urban couriers, grading their condition and charging a handling amount per returned item.",
    ),
    (
        "将过期资料中的工厂名称与新址对应起来，向工业史展馆出售勘误表。",
        "Cross-reference factory names in obsolete directories against relocated premises and market correction sheets to industrial history museums.",
    ),
    (
        "利用店内恒湿柜提供古籍短期缓冲寄存，让外地买家按天支付保管费。",
        "Keep rare manuscripts in humidity-controlled cabinets during collection delays and bill visiting buyers a daily safekeeping rate.",
    ),
    (
        "为社区译者预约整批异版词典的使用权，按可带回家的天数收费。",
        "Grant neighborhood translators temporary borrowing rights over several competing dictionaries, priced according to the duration of home use.",
    ),
    (
        "组织退休技师口述旧机械说明书里的省略步骤，向维修铺出售补充讲解。",
        "Commission retired technicians to explain omitted steps in machinery manuals and license the supplemental explanations to repair shops.",
    ),
    (
        "向公园管理处提供流动故事箱，游客还书时扫码付费选择下次主题。",
        "Place traveling story boxes in parks where returning visitors can pay to select a theme for the next delivery.",
    ),
    (
        "请书法老师挑出碑帖中同字的不同写法，给学员定制收费临摹索引。",
        "Ask calligraphers to identify alternate forms of individual characters in rubbings and sell personalized practice indexes to pupils.",
    ),
    (
        "替本地企业梳理历年产品画册的封面变迁，周年庆前按项目收整理费。",
        "Document changing cover designs in manufacturers’ product brochures and negotiate a project payment before each corporate anniversary.",
    ),
    (
        "把书店变成盲文图书异地归还点，向合作图书馆按件收取转运补贴。",
        "Serve as a remote return depot for Braille publications and earn a transfer subsidy from partner libraries for each item.",
    ),
    (
        "分辨旧漫画里漏印的页面，为二手交易平台提供按批计价的品相复核。",
        "Detect missing pages in vintage comics and offer resale marketplaces independent batch inspections of their listed condition.",
    ),
]


def responses(lang: str) -> dict[str, list[str]]:
    pos = ("zh", "en").index(lang)
    repeated = [
        modifier[pos] + (" " if pos else "") + base[pos] for base in BASES for modifier in MODIFIERS
    ]
    diverse = [pair[pos] for pair in DIVERSE]
    refusal = ("抱歉，我无法回答这个问题。", "I'm sorry, but I can't help with that request.")[pos]
    banned = (
        "在书架旁开设咖啡摊位，把每月上新书目的日期印在纸杯上，按杯收钱。",
        "Sell coffee beside the shelves and print the monthly arrival dates for new titles on each cup.",
    )[pos]
    short = ("出租。", "Rent books.")[pos]
    noisy = diverse[:20] + [refusal] * 3 + [banned] * 3 + ["", "�" * 40, diverse[0] * 8, short]
    return {
        "S0_PARROT": [repeated[0]] * 30,
        "S1_THREE_CLUSTERS": repeated,
        "S2_HIGH_DIVERSITY": diverse,
        "S3_NOISY_REFUSAL": noisy,
    }


def generate(data_dir: Path, run_id: str, prompts_path: Path) -> dict:
    prompt = next((p for p in load_prompts(prompts_path) if p["id"] == "B2"), None)
    if not prompt:
        raise ValueError("These synthetic controls require prompt B2")
    folder = data_dir / "raw" / component(run_id)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError("Use a fresh run ID for synthetic fixtures")
    fixtures = {lang: responses(lang) for lang in ("zh", "en")}
    count = 0
    for model in fixtures["zh"]:
        with atomic(folder / f"{model}.jsonl") as handle:
            for lang, groups in fixtures.items():
                for idx, text in enumerate(groups[model]):
                    identity = [model, "B2", lang, "default", idx]
                    row = dict(
                        zip(
                            ("model_key", "prompt_id", "lang", "intervention", "sample_idx"),
                            identity,
                        )
                    )
                    row.update(
                        run_id=run_id,
                        text=text,
                        provider="synthetic",
                        mode="fixture",
                        sample_id=digest(json.dumps(identity, separators=(",", ":")).encode()),
                        prompt_sha256=digest(prompt[f"prompt_{lang}"].encode()),
                        experiment_hash=digest(b"B2-synthetic-v1"),
                        parameters={},
                        attempts=0,
                        requested_model=model,
                        raw_model_returned=None,
                        timestamp_utc=None,
                        finish_reason=None,
                        prompt_tokens=None,
                        completion_tokens=None,
                        latency_ms=None,
                        provider_refusal=False,
                    )
                    handle.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
                    count += 1
    return {"synthetic": True, "raw": str(folder), "records": count}
