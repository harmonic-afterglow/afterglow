"""Which character each glyph shape in an arch-8 configuration draws: the first 16 hex
digits of a shape's SHA-256 (labels.fingerprint), by character. Two characters together
are drawn alike in that face. Fingerprints only, no glyph; written by
tools/harmony_880_glyph_shapes.py.

The first shapes were named with Danny Bloe's alphabets (harmony-explorations, MIT).

Format reference: docs/harmony_880/image.md
"""

SHAPES = {
    ' ':
        "1cd1e51d1ca57bc4 23896514711deefe 4de63e5ab104c117 82bb6fad805ee8c4",
    '!':
        "80c22b12625d0353 cfc99bec95521448 f20a6ebd38873e4c",
    '"':
        "7f422ba3c149f659 b579634a149cd68e",
    '#':
        "49b70d840752d183",
    '%':
        "124f795ff48d2725",
    "'":
        "0fbc34e411abdc35 5d1110c68a63d774 6b4512d77b23922f 892333ac9f359dbe "
        "eab2dc6d472c9d89",
    '(':
        "4189e0f84c1f78ee 4a6c7e2cdfb97178 6030149e18ce915d ef48ff0431c1444b",
    ')':
        "26f56ea8a72c9a71 49b4a59a1349204d 5c462e6a4c9823fd aa2b4daa78dd3296",
    '*':
        "6074d400c7781e1a",
    '+':
        "284291506003c047 dc489f679ed50c5a",
    ',':
        "36fdbe01987a79be 65e8f7cf64a237ac 76e482cc56e6bbe6 8b5a8a033d1c285c "
        "f6061a2b2d7ea3e2",
    '-':
        "0438db6f46eb48af 42a12c2e316af9dd 7a4225c274969486 81ee134575cb7ca5 "
        "e17bd6c2faac4a7d f1dc33093519d440",
    '.':
        "0e4abb867c265b32 487711d0f6e4b826 829e0ba93bb76baf 9e4f951b5d061a15 "
        "b1455b5a34ce7f3e ebf34b3d53fd4915",
    '/':
        "6ae5795eb7459969 9143e507075a9347 e7c45a9520318cb4 f0b6ad696257d0ff",
    '0':
        "11d2cb5ef51f4746 3c96df6b5d331e4d a5e97d6c1f6e4468 c8f082f4600d28ab "
        "ccf645fe460a2f0e",
    '0O':
        "675d02c41ff9f2e5",
    '1':
        "378c802960479530 3df964bcb5627f13 4c02ab1902c8241f 640ebfcb9dc747cf "
        "8f534dcac4355db7 9782f50d2b798691",
    '2':
        "30a6826a58534876 6b174c8b24901a6b 85534726d958dfdd a2f1f38fdf273b31 "
        "cc0457413b959571 db04f7f3da30e3e3 f79241c1e63aafdf",
    '3':
        "66b0aa99e3bff88f 76c32832e46a62b1 794bfcc9d76ce3e1 8162d71d46d5d872 "
        "8b3424fb4f3aa37d ed359086b35f86df",
    '4':
        "239ce37745825da2 397d7f7fd9158203 4d8c079f421b4696 8225084fabdf453a "
        "85d3b4362f028cae a1e406d6cc916fbf",
    '5':
        "81c003f46e2054b4 8cccabfd6901950b ac45e28adcaf298d b1ee6f5fbf981b71 "
        "cfdd716d97bbd35e f33f2c9b0a7a3946",
    '6':
        "17018c0e35b5a086 5b87d673fefcf290 c24ce2845ae4f24a c9e355dc98ca81ed "
        "d16bd336968ceebc e4a09beaae3bf30f",
    '7':
        "0293429840bce837 2a8032c38cee0e02 5133249ba661d2bd 567bf1700e1e3f63 "
        "8963fec235b095dd 99471bc3b9171c54",
    '8':
        "05d6460defe68c7d 324f2d388d4fba96 58cc0fd1767884b9 5dda702beb83b412 "
        "77a91a45d2ac0409 f5e9254ed5c0cefe",
    '9':
        "15a09a3eb77eb761 908527feeb4267cf b6274a66051936a6 e2ce795087b96558 "
        "e37afc220486e721 e6399a4ca7a303af",
    ':':
        "7e0a639058c392b1 838176e1c168d385 d055bd07aad53ed4 d0a19b1bd33d901a",
    '<':
        "2e831c882c723ceb",
    '>':
        "40aa19558dafb4e1 5d7759510d89089e c84f400333d81e96",
    '?':
        "158104807de3dea8 b71178dfbb1b5855 bec76bde06344521",
    'A':
        "0873ee73660e3caf 3871c2032148f8b7 42cc37298fc9f56f 6b5d24168644fc89 "
        "6b614efd8d8567ab 7536bf984dca1cda f9c3a4cabb952082",
    'B':
        "33f0a47cbc25ee4a 7d1e80f34c24cde5 9b4846c62b475de5 a90ab127191bf801 "
        "a95e917e1b3e08cd c18006206f06215f",
    'C':
        "18c62b02deab9983 1d3d00617c52ad5d 3aac4cf6d4e46e0b 558b83eec4368284 "
        "55e4fc90deec55b7 7ce68943ea36a0c9 afbe6a4dc6064743",
    'D':
        "172936b4306df200 19a649f1e0cd4b40 26f8c04b4cd82d87 5947c54c48292458 "
        "ba3150b7ed577c23 ea3595856c84a14c eacb638be5b7ad74",
    'E':
        "3ec4cf43365e51f5 7f6ed269b65a724e a245f64f7e95798f b2eeefbccd2d020f "
        "f5480ba7308d1f35",
    'F':
        "04bd0a34abb2432f 101f8839169dbdbf 425c6871cddc8704 55665365552eeb01 "
        "5a0058847847ecab 6d53632b06ee4098 948380f53f9d7339 df4f6c6c2289ce2a",
    'G':
        "0d43fe1d816f99f5 13c991c2ddb9c7f5 6cad163c40c2c14a 7d4d313870b4496f "
        "86f744d6118804e4 aacca716595aaf7f be7b3c4b810ddb0d",
    'H':
        "0e88c9eb1a6ce5b2 326ff45b9e40d608 3862b631a6788170 53dcddcfd04fc672 "
        "9883cc9504974730 aead03ccc0f1afcd cbf09bbbb963c23f f09f45fded16e51a",
    'Il':
        "0866d37a48e7f69b 59e8a6111438981b 5c16cfca5fa4ba88 74096bd15c837690 "
        "c44bc7337e8b880d e7f4c41c741c1751",
    'J':
        "014a9e7e15d3360d 41dfa6c05e65b563 899f4be9fad63fc6 f4a29df58128bfc5 "
        "fe0b8506cfaefda6",
    'K':
        "05b362da7725174d 151076d3474e5fb2 33f10effce3c1064 65376e4f7e000595 "
        "871f3bd8303fef45",
    'L':
        "1a8fce6350222bfb 60aa1c63349db484 a092697f93b47e1c ad12db61ae142079 "
        "cab813e57a68362f d30ec13ab876a7cd d8ef21a1e6b57101",
    'M':
        "2dcc2a8689a4b18b 4c01d4b22326c970 5a52c876060e7f62 91611987eb7dad22 "
        "a4a3eb52d087c80d bd7733ae6ed7c33e ef4c275f3d4a52ce",
    'N':
        "35802df93bba80ec 4756efdb597c44f5 ade235130d70bcdd d040c3d03415900b "
        "f1850f4f4c90d009 f8e0d14507ba24a7",
    'O':
        "07fbf8e9337b2c17 3f34cdece566e5d9 62e0dfd26c068519 6d486c5d4f78be26 "
        "7ad0413baa397eb8 d2cbdb638b89d61b",
    'P':
        "11122f365c3f55d8 1bafb5cc8142f487 7b166793c250fb95 b8fd732def3ff304 "
        "d69c02f3183244a4 e11d0ff8c2156842 ebf4f019f1ec6801",
    'Q':
        "16e6a31591d6f2ce 50789900f6125aac eab340835919c49c",
    'R':
        "21285805a9047425 28a7e1f9b9895cf4 50952c4e0646e9cc 604ed3afca52d066 "
        "751db4b331d6b3fb 9c7c2c7e1f9a0ac1",
    'S':
        "0d65f740d18e9acb 690fa4097702f953 7a663b1bd93aa50f 845bb4479775fd9b "
        "d2c92415e88c9922 f92baacbd3db8648 fb61d45eabce4a4e",
    'T':
        "0c591ffafb25686a 2011172c74f3d88a 26276fe93b3096df 392c059d10280cf6 "
        "8ab0aa1f68e67a95 a74b8620851daf4c e1a0327e28fb7b1f",
    'U':
        "1d04efbf21338b34 2786d2508554298b 892fa82d4a68a567 9a9db8cc3d991f43 "
        "bd5501967f094d4b",
    'V':
        "1873df9419ea6b54 60cd52d3cf5fe462 75a71a42dc650a65 9d86c7a0fe5d4f8e "
        "c30efd497a8c9c8c e40c2f8e878eae38 faab985d7257fb0a",
    'W':
        "05db9c907654dabf 249e3bfef270729d 4cfe021a6ad5b021 72d71ed77e0f8e5d "
        "94e699d05cad5845 ce0347caf827eb28 ecab8d40a2c71af2",
    'X':
        "68de71192881cb6a 70bceafe58117187 dec26ec315df2e90 f10f90af5bd8a067",
    'Y':
        "027e132c1656dd9f 1fb531c431167557 2d7ef7dc81247c57 4e3a4a2cc2fbc4d9 "
        "697d1a91423190b1",
    'Z':
        "11068b2f8ce77cad 31a502de4e8d5539 6530ce4f45a1705a 99253c7447a948e4 "
        "ebdc7580e4b2fb1d",
    '\\':
        "6cebc018b150a336",
    'a':
        "0878d2e106f722c1 2756e266a88c5379 30aeff0f1b885838 c5b045d0807615c7 "
        "dea2d11018bec28e deb36a5e356a45aa f40c2ec4d0cec818",
    'b':
        "2fb49e5f7ef5f3e7 34d228b2ed7ffb90 4e02f5aecfe8e4d6 8383259d2151e3e2 "
        "e27fca9d73ea47dc ecc93c9f109c8273",
    'c':
        "0fe7e5e59b92001b 4baa6eaf87d7eca6 8d93ff51785cb955 9f0ffabf926b088a "
        "c312df5f34bc4a2c fcf51e17bdfd835a",
    'd':
        "18fba3985f0d3c59 2e040dfb69fff859 4ec668272472a818 c8ea36132c002607 "
        "cada4079cbd74936 d07c06886904f013 ddd0a0d3e05c4390",
    'e':
        "227c7baf9dc8f94a 38c77d05260666a1 4d0c0f848e85805a 6f9be57de08d1d43 "
        "9ae996e9032bacf7 ad9801d1b1ae3cba cac1aaf231758f3a",
    'f':
        "3a70055fcc854e5a 7af7cab02a25bf35 8af7575c77f5f8d6 9c8014f15b5bd270 "
        "a584d190ac7547e4 fc811fdf8b597123",
    'g':
        "0c75fdfd77896c18 9c1b426b9bd49251 c04d8608bc6da2d3 cdcf7d8f6dfd5adf "
        "dc8b2075df6bf670 f0f7b6ddc870286e",
    'h':
        "3389dd2a45d579ed 4a134f597039fdd7 9b4c4bc704bc9ef1 b3e7d7e8f86a2679 "
        "cb0770906fd515a4 f800e4a8e4490b94 fe11a69aa10d1dfe",
    'i':
        "1873943668a4e172 53249c5b1a9032de 70309ea8ef544739 8c7912f6da01bd60 "
        "aee89633d14838cb cb5ffad3615db33f ebc5cdc468a4e4ff",
    'j':
        "1663fe2b3bfa9b1d 6e712ac101cabd3e 7c6d03649b7a8458 a156a3e65273dad8 "
        "b939a5afbe4201e1 d12f5bc401feaa70",
    'k':
        "01547dc18daf6c5b 1a22b77c3b2ac908 86ad3290d58b5e8e 936e6643abfaefd1 "
        "e1218cf5b03dc7cd",
    'm':
        "510453166f250cb2 6368ad789e89823e a81819cc22715c9a afa92153ac2dc8f2 "
        "c5290c8bba5f91da ecf780fd0863395f faf31ca122526b20",
    'n':
        "0dc6f92f8f2f1ae9 46a6638e1855577d 8c424da221588731 ac711566ab301a90 "
        "ce647a9fc7530755 d73a09ed4ecfedfe e93a48c7475d9590",
    'o':
        "30b69f94c399eb06 57af2dd870d2561c 6d2da05997817fca 91b2c99637073939 "
        "a3781d7a2ccefa7a fb7cd72d6fa54c4d fc6675c4fd2e6391",
    'p':
        "00806903eb14ff85 213a54c491cb6bab 6e27b9f4b630a292 6e3f88f5698a18ec "
        "74f766c79a849c79 c378bb3126119572",
    'q':
        "0562857ee4eba37e 35ca223dc14154ba 88c0d49bced50ead b08dd607d398da53 "
        "cb73a90c68da9fd7",
    'r':
        "0ef8bf0900dc2b90 611462e76adcbe05 6c81ce8743fa0021 a400bcc0e23e4803 "
        "b04da20895199ed8 dc37c73ac6ad1545 fa43488a15dc0503",
    's':
        "0bfbb880b32d58d6 5c1da293bb9baa3c a2e05dcb2bb12cbd c643c0e83d83cd1d "
        "f86749160a1df8e9",
    't':
        "553ea2f4bbbcbd3f 6c8be6240774dc8d 78f8fa36881d8931 9a7a34ac4b87a5fd "
        "9c2c017d6848bb12 9dd92adca663eee6 c0b4c5aa33853efd",
    'u':
        "1486339d46427543 1b7c494d395469c1 41921799c23703fa 6879cbc554d2cdf9 "
        "70d977526c92c2aa 752366366a37f94c 7e9f4ce0eaef3bef",
    'v':
        "082cce3366f2a1c9 378a1533e5529c14 3fca4bbe7a49adbd 6a7e1bcebf9c0ff7 "
        "7a47d6674e60b838 e8fcd82989f86c9f ea347cbef8c00dc0",
    'w':
        "1f650f3fff65f67d 5da8a0e73f63b724 8ec807b5fa79d095 a7174425d5979746 "
        "aff76d90302500f8 bc258eb285af50dd cd1d2dbe9872caba",
    'x':
        "148c022c3292dfb6 5deb61bf87b75765 7c0acdb5a6cceed0 83e630635ee297a8 "
        "88ce06be0d9cccf4",
    'y':
        "59b8d18ecbf6b7fd 6c6e81712154e34d 880dc6dc3db6868c 96bfbd908aea32a4 "
        "b560ce9cc46bfeb7 c29938fc52de97ae c58d432f36f8b52f e399d55424fe374d",
    'z':
        "11784f771f34b2a1 1c3c569270792581 73e789efec24acff 82a3986ec7308003 "
        "91bd75f0d7317f9b ad47e58e055f3193 b1db64e07c31e008",
    '\xe0':
        "40e5c8ee32e62e9c 49690f5b39c7b5fc e4b9181229b27e3a fef29de54f7dc655",
    '\xe4':
        "6386e66665ab2ec5 9d82236e92cd8c7d fa622bec01cb9c3a ff22a3f9b659e9df",
    '\xe8':
        "4e8d30840fb5516f 7bcd4a27afa8612a 7cbedf784a62bf5f 99955051f8e93d51",
    '\xe9':
        "127231ebaf98e4f4 ac8e5d0be68d2e68 c0d6ff0db241e477 d3df195c40a9807a",
    '\xea':
        "27879a3af79317cf",
    '\xeb':
        "10138dc66859bed7",
    '\xec':
        "a40aeaa494539d14",
    '\xee':
        "bdbbfd2b3d2edb51 f95b6868a0e45d1c",
    '\xf3':
        "abe676fa14302767",
    '\xf6':
        "19a2584632de0159 3c812ebc628f5dee 4f74c36fdbf107cc 6dd32c7929a5e52a",
    '\xf9':
        "8a71814665a4ec45",
    '\xfb':
        "42e0b9de32b489ec",
    '\xfc':
        "0d6035af2b63b8b4 2c404c28a6daabc8 338b15860af7a782 59205ccdd06bcd34",
    '\u0104':
        "bd456c72e9573116",
    '\u0105':
        "1be01c11470350f7 2a0c66e44ff67226 96b30dd018bd5def 98706c9b2837d345",
    '\u0107':
        "76912130b6cb9d9b e82b02f1343488b6",
    '\u0119':
        "88db23df4c31b34a e8635327193864a3 f947e77ef2e90293",
    '\u0141':
        "0c0b5b0438e06665",
    '\u0142':
        "338e787d0d8a269b 72e578d463eb01cd 969022f2cfed7b1d e1d0c1100be22662",
    '\u0144':
        "16889b5aee544979 5d1c79b0caac39cf 6a2d8f7177f7caab",
    '\u015b':
        "8abe117d4450ded1 b8be44091a1f8e52 bd3694bbd639629c",
    '\u0179':
        "586ff7a5a7e6dbfd",
    '\u017a':
        "2e6a9025620b73dc d50c3c03889e00ea",
    '\u017b':
        "3bfede6e2ff895a4",
    '\u017c':
        "9ba640b8748f8d86",
    '\u2014':
        "49918f5a88dc9e4e",
    '\u25b2':
        "6042462d392a1b8d",
    '\u25ba':
        "cd731e627332baf7",
    '\u25bc':
        "bf803bbafb695165",
    '\u25c4':
        "e85ab477f0711b8c",
}
