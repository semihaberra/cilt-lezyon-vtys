import argparse
import os
import time
from datetime import datetime

import psycopg


def yenile():
    baslangic = time.perf_counter()

    with psycopg.connect(
        os.environ["POSTGRES_DSN"],
        autocommit=True
    ) as con:

        con.execute("""
            REFRESH MATERIALIZED VIEW CONCURRENTLY
            public.mv_teshis_ozeti
        """)

        toplam = con.execute("""
            SELECT COALESCE(SUM(lezyon_sayisi), 0)
            FROM public.mv_teshis_ozeti
        """).fetchone()[0]

    sure = (time.perf_counter() - baslangic) * 1000

    print("Yenileme zamani:", datetime.now().isoformat())
    print("Toplam lezyon:", toplam)
    print(f"Yenileme suresi: {sure:.3f} ms")
    print("MATERIALIZED VIEW YENILEME BASARILI", flush=True)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--aralik-saniye",
        type=int,
        default=0
    )

    args = parser.parse_args()

    if args.aralik_saniye < 0:
        parser.error("Aralik negatif olamaz.")

    while True:
        yenile()

        if args.aralik_saniye == 0:
            break

        time.sleep(args.aralik_saniye)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Yenileme durduruldu.")
