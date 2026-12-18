def sql_test_govdesi(metin):
    satirlar = metin.strip().splitlines()

    if (
        len(satirlar) < 3
        or satirlar[0].strip().upper() != "BEGIN;"
        or satirlar[-1].strip().upper() != "COMMIT;"
    ):
        raise ValueError("SQL transaction sinirlari gecersiz.")

    return "\n".join(satirlar[1:-1])
