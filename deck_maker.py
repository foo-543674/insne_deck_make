#!/usr/bin/env python3
"""インセインデッキメーカー - ココフォリア用デッキデータ作成ツール"""

import json
import os
import sys
import zipfile
from pathlib import Path


def load_data(json_path: str) -> dict:
    with open(json_path, encoding="utf-8") as f:
        return json.load(f)


def extract_cards(data: dict) -> list[dict]:
    """デッキからカード一覧を抽出する。"""
    cards = []
    decks = data.get("entities", {}).get("decks", {})
    for deck_id, deck in decks.items():
        for card_id, card in deck.get("items", {}).items():
            memo = card.get("memo", "")
            lines = memo.strip().split("\n")
            name = lines[0] if lines else "(名前なし)"
            cards.append({
                "deck_id": deck_id,
                "card_id": card_id,
                "name": name,
                "memo": memo,
                "imageUrl": card.get("imageUrl", ""),
            })
    cards.sort(key=lambda c: c["name"])
    return cards


def display_cards(cards: list[dict], verbose: bool = False):
    """カード一覧を表示する。"""
    print(f"\n全 {len(cards)} 枚のカード:")
    print("-" * 60)
    for i, card in enumerate(cards, 1):
        if verbose:
            memo_lines = card["memo"].strip().split("\n")
            effect = "\n".join(f"       {line}" for line in memo_lines[1:] if line.strip())
            print(f"  {i:3d}. {card['name']}")
            if effect:
                print(effect)
            print()
        else:
            print(f"  {i:3d}. {card['name']}")
    print("-" * 60)


def parse_selection(input_str: str, max_num: int) -> list[int]:
    """ユーザー入力をカード番号リストに変換する。

    対応形式: "1,3,5", "1-5", "1-3,7,10-12", "all"
    """
    input_str = input_str.strip()
    if input_str.lower() == "all":
        return list(range(1, max_num + 1))

    selected = set()
    parts = input_str.replace("、", ",").replace("　", " ").split(",")
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if "-" in part or "ー" in part:
            part = part.replace("ー", "-")
            try:
                start, end = part.split("-", 1)
                start, end = int(start.strip()), int(end.strip())
                if start < 1 or end > max_num:
                    print(f"  警告: 範囲 {start}-{end} の一部が範囲外です (1-{max_num})")
                for n in range(max(1, start), min(max_num, end) + 1):
                    selected.add(n)
            except ValueError:
                print(f"  警告: '{part}' を解釈できませんでした。スキップします。")
        else:
            try:
                n = int(part)
                if 1 <= n <= max_num:
                    selected.add(n)
                else:
                    print(f"  警告: {n} は範囲外です (1-{max_num})")
            except ValueError:
                print(f"  警告: '{part}' を解釈できませんでした。スキップします。")
    return sorted(selected)


def search_cards(cards: list[dict], query: str) -> list[int]:
    """カード名で検索し、該当する番号リストを返す。"""
    results = []
    for i, card in enumerate(cards, 1):
        if query.lower() in card["name"].lower() or query.lower() in card["memo"].lower():
            results.append(i)
    return results


def build_output(data: dict, cards: list[dict], selected_indices: list[int],
                 source_data_dir: str, token_path: str, output_path: str):
    """選択したカードだけで構成されたZIPを作成する。"""
    selected_cards = [cards[i - 1] for i in selected_indices]

    # 必要な画像ファイル名を収集
    needed_images = set()
    for card in selected_cards:
        if card["imageUrl"]:
            needed_images.add(card["imageUrl"])

    # デッキのカバー画像も追加
    decks = data.get("entities", {}).get("decks", {})
    for deck in decks.values():
        cover = deck.get("coverImageUrl", "")
        if cover:
            needed_images.add(cover)

    # 新しい__data.jsonを構築
    new_data = {
        "meta": data["meta"],
        "entities": {
            "room": data["entities"].get("room", {}),
            "items": {},
            "decks": {},
            "notes": {},
            "characters": {},
            "effects": {},
            "scenes": {},
            "savedatas": {},
            "snapshots": {},
        },
        "resources": {},
    }

    # デッキを再構築（選択カードのみ）
    for deck_id, deck in decks.items():
        new_deck = {k: v for k, v in deck.items() if k != "items"}
        new_items = {}
        for card in selected_cards:
            if card["deck_id"] == deck_id:
                new_items[card["card_id"]] = {
                    "imageUrl": card["imageUrl"],
                    "memo": card["memo"],
                }
        new_deck["items"] = new_items
        new_data["entities"]["decks"][deck_id] = new_deck

    # resourcesを必要なもののみ
    original_resources = data.get("resources", {})
    for img in needed_images:
        if img in original_resources:
            new_data["resources"][img] = original_resources[img]

    # ZIP作成（全ファイルをルート直下にフラットに配置）
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # __data.json
        json_str = json.dumps(new_data, ensure_ascii=False, indent=2)
        zf.writestr("__data.json", json_str)

        # .token
        if os.path.exists(token_path):
            zf.write(token_path, ".token")
        else:
            print(f"  警告: .token ファイルが見つかりません: {token_path}")

        # 画像ファイル（ルート直下に配置）
        for img in needed_images:
            img_path = os.path.join(source_data_dir, img)
            if os.path.exists(img_path):
                zf.write(img_path, img)
            else:
                print(f"  警告: 画像ファイルが見つかりません: {img}")

    return len(selected_cards), len(needed_images)


def main():
    # パス設定
    script_dir = Path(__file__).parent
    json_path = script_dir / "__data.json"
    data_dir = script_dir / "data"
    token_path = script_dir / "resources" / ".token"
    default_output = script_dir / "output.zip"

    if not json_path.exists():
        print(f"エラー: {json_path} が見つかりません。")
        print("__data.json をこのスクリプトと同じディレクトリに配置してください。")
        sys.exit(1)

    if not data_dir.exists():
        print(f"エラー: {data_dir} が見つかりません。")
        print("data/ フォルダをこのスクリプトと同じディレクトリに配置してください。")
        sys.exit(1)

    if not token_path.exists():
        print(f"警告: {token_path} が見つかりません。.tokenなしで続行します。")

    print("=" * 60)
    print("  インセインデッキメーカー")
    print("  ココフォリア用カスタムデッキ作成ツール")
    print("=" * 60)

    data = load_data(str(json_path))
    cards = extract_cards(data)

    if not cards:
        print("エラー: デッキにカードが見つかりませんでした。")
        sys.exit(1)

    # 表示モード選択
    print("\n表示モードを選択してください:")
    print("  1. カード名のみ")
    print("  2. カード名 + 効果テキスト")
    mode = input("\n選択 (1/2) [1]: ").strip() or "1"
    verbose = mode == "2"

    display_cards(cards, verbose=verbose)

    # カード選択ループ
    selected = set()
    while True:
        print(f"\n現在の選択: {len(selected)} 枚")
        print("\nコマンド:")
        print("  番号入力  - カードを選択 (例: 1,3,5 / 1-5 / 1-3,7,10-12)")
        print("  s 検索語  - カード名・効果で検索 (例: s トリガー)")
        print("  v         - 表示モード切替")
        print("  l         - 選択済みカード一覧")
        print("  c 番号    - 選択解除 (例: c 1,3)")
        print("  r         - 選択をリセット")
        print("  d         - 完了してZIP作成")
        print("  q         - 終了")

        cmd = input("\n> ").strip()
        if not cmd:
            continue

        if cmd.lower() == "q":
            print("終了します。")
            sys.exit(0)

        elif cmd.lower() == "d":
            if not selected:
                print("  カードが選択されていません。")
                continue
            break

        elif cmd.lower() == "v":
            verbose = not verbose
            display_cards(cards, verbose=verbose)

        elif cmd.lower() == "l":
            if not selected:
                print("  まだカードが選択されていません。")
            else:
                print(f"\n選択済み ({len(selected)} 枚):")
                for i in sorted(selected):
                    print(f"  {i:3d}. {cards[i - 1]['name']}")

        elif cmd.lower() == "r":
            selected.clear()
            print("  選択をリセットしました。")

        elif cmd.lower().startswith("c "):
            to_remove = parse_selection(cmd[2:], len(cards))
            removed = selected & set(to_remove)
            selected -= removed
            if removed:
                names = ", ".join(cards[i - 1]["name"] for i in sorted(removed))
                print(f"  選択解除: {names}")
            else:
                print("  該当するカードは選択されていませんでした。")

        elif cmd.lower().startswith("s "):
            query = cmd[2:].strip()
            if not query:
                print("  検索語を入力してください。")
                continue
            results = search_cards(cards, query)
            if results:
                print(f"\n検索結果 ({len(results)} 件):")
                for i in results:
                    mark = "*" if i in selected else " "
                    print(f"  {mark} {i:3d}. {cards[i - 1]['name']}")
                add = input("\nこれらを選択に追加しますか？ (y/番号指定/n) [n]: ").strip()
                if add.lower() == "y":
                    selected.update(results)
                    print(f"  {len(results)} 枚を追加しました。")
                elif add.lower() != "n" and add:
                    to_add = parse_selection(add, len(cards))
                    valid = [n for n in to_add if n in results]
                    selected.update(valid)
                    if valid:
                        names = ", ".join(cards[i - 1]["name"] for i in valid)
                        print(f"  追加: {names}")
            else:
                print(f"  '{query}' に一致するカードが見つかりませんでした。")

        else:
            to_add = parse_selection(cmd, len(cards))
            if to_add:
                selected.update(to_add)
                names = ", ".join(cards[i - 1]["name"] for i in to_add)
                print(f"  追加: {names}")
            else:
                print("  有効な番号がありませんでした。")

    # 出力先
    output_name = input(f"\n出力ファイル名 [{default_output.name}]: ").strip()
    if not output_name:
        output_path = str(default_output)
    else:
        if not output_name.endswith(".zip"):
            output_name += ".zip"
        output_path = str(script_dir / output_name)

    # ZIP作成
    print("\nデッキデータを作成中...")
    card_count, img_count = build_output(
        data, cards, sorted(selected), str(data_dir), str(token_path), output_path
    )

    print(f"\n完了!")
    print(f"  カード数: {card_count} 枚")
    print(f"  画像数:   {img_count} ファイル")
    print(f"  出力先:   {output_path}")
    print(f"\nこのZIPをココフォリアにインポートしてください。")


if __name__ == "__main__":
    main()
