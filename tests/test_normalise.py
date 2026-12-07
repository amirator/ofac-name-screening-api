from screening.normalise import normalise, reorder_individual, sorted_key


def test_reorders_ofac_surname_first():
    assert reorder_individual("MOHIESNEJAD, Khaled") == "Khaled MOHIESNEJAD"
    assert normalise("MOHIESNEJAD, Khaled", individual=True) == "khaled mohiesnejad"


def test_accents_and_case_are_folded():
    assert normalise("MUÑOZ Pérez") == normalise("munoz perez") == "munoz perez"


def test_non_latin_script_is_transliterated():
    assert normalise("Сбербанк") != ""  # Cyrillic -> ASCII via Unidecode
    assert normalise("Сбербанк") == "sberbank"


def test_legal_forms_removed():
    assert normalise("MERCHANT SUPREME CO., LTD.") == "merchant supreme"
    assert normalise("Joint Stock Company Sberbank") == "sberbank"
    assert normalise("Acme Limited Liability Company") == "acme"
    assert normalise("Icon Enterprises, Inc.") == "icon enterprises"


def test_one_edit_typo_in_legal_word_is_corrected():
    assert normalise("LIMITED LIABILITY CZMPANY TPK FOLIPLAST") == "tpk foliplast"


def test_transliterated_russian_legal_forms_removed():
    assert normalise("OBSHTESTVO S OGRANICHENNOY OTVETSTVENNOSTYU SUPRIM EF IKS") == "suprim ef iks"
    assert normalise("AKTSIONERNOE OBSCHESTVO YALTINSKAYA") == "yaltinskaya"


def test_legal_form_only_name_is_kept():
    assert normalise("LLC") == "llc"


def test_ampersand_apostrophe_punctuation():
    assert normalise("Smith & Sons") == "smith and sons"
    assert normalise("MATAJER NOVIN MADA'EN") == "matajer novin madaen"


def test_empty_and_symbols():
    assert normalise("") == ""
    assert normalise("...") == ""


def test_sorted_key_is_order_insensitive():
    assert sorted_key("cuba banco nacional de") == sorted_key("banco nacional de cuba")
