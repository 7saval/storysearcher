# 실행 20 vs 24 vs 25 질의별 nDCG@10 (각색 제외, 2026-12-09)

- 20 = OpenAI + 번역(기준선, D-043), 24 = bge-m3 + 번역, 25 = bge-m3 + 한국어 원문. 라벨: labels_v1.csv(커밋 7319733).
- W 질의는 번역이 적용되지 않아 24와 25가 같다.

| 질의 | 질의문 | 실행20 | 실행24 | 실행25 | 24-20 |
|---|---|---|---|---|---|
| N01 | 도플갱어 소재의 작품 | 0.645 | 0.178 | 0.000 | -0.467 |
| N02 | 재난으로 인해 소동이 벌어지는 이야기 | 1.000 | 0.397 | 0.716 | -0.603 |
| N03 | 여러 인물들이 주인공으로 나오는 떼주물 | 0.355 | 0.442 | 0.259 | +0.086 |
| N04 | 탈출하는 이야기 인데 시즌제 빼고 | 0.389 | 0.376 | 0.317 | -0.013 |
| N05 | 사회 부조리를 다룬 이야기 | 0.821 | 0.922 | 0.894 | +0.101 |
| N06 | 사람이 많이 죽는 이야기인데 의학물 빼고 | 0.565 | 0.379 | 0.878 | -0.186 |
| N07 | 괴물이 나오는 작품 | 1.000 | 0.656 | 0.647 | -0.344 |
| N08 | 한 남자가 사랑하는 여자를 만나기 위해 매일 파티를 여는 이야기 | 0.422 | 0.497 | 0.200 | +0.075 |
| N09 | 기억상실증에 걸린 사람이 사건을 기억하기 위해 몸에 타투를 새기는 이 | 0.658 | 0.741 | 0.633 | +0.083 |
| N10 | 청소년이 주인공인 이야기인데 판타지 장르 빼고 | 0.592 | 0.333 | 0.208 | -0.259 |
| N11 | Works featuring a doppelgänger theme | 0.476 | 0.307 | 0.307 | -0.168 |
| N12 | A story about the chaos that unfolds d | 0.972 | 0.567 | 0.567 | -0.405 |
| N13 | An escape story, but no TV shows with  | 0.184 | 0.156 | 0.156 | -0.028 |
| N14 | A story that addresses social injustic | 1.000 | 0.801 | 0.801 | -0.199 |
| N15 | A work set in a dystopian world of the | 1.000 | 0.895 | 0.895 | -0.105 |
| N16 | A story about a murder taking place at | 0.732 | 0.678 | 0.678 | -0.055 |
| N17 | A story featuring a mentally deranged  | 0.977 | 0.880 | 0.880 | -0.097 |
| N18 | Superhero genre | 1.000 | 0.873 | 0.873 | -0.127 |
| N19 | The characters exchange letters. | 0.898 | 0.745 | 0.745 | -0.153 |
| N20 | A work with a female protagonist | 1.000 | 0.593 | 0.593 | -0.407 |
| W01 | Parasite | 0.410 | 0.321 | 0.321 | -0.089 |
| W02 | Train to Busan | 0.998 | 0.790 | 0.790 | -0.208 |
| W03 | Memories of Murder | 0.721 | 0.738 | 0.738 | +0.017 |
| W04 | Bugonia | 0.930 | 0.256 | 0.256 | -0.675 |
| W05 | The Witch: Part 1. The Subversion | 0.978 | 0.000 | 0.000 | -0.978 |
| W06 | Tidal Wave | 0.294 | 0.092 | 0.092 | -0.203 |
| W07 | No Country for Old Men | 0.785 | 0.505 | 0.505 | -0.280 |
| W08 | Memento (film) | 0.666 | 0.183 | 0.183 | -0.483 |
| W09 | Psycho | 0.844 | 0.340 | 0.340 | -0.504 |
| W10 | Iron Man (2008 film) | 1.000 | 0.936 | 0.936 | -0.064 |
| W11 | House of Hummingbird | 0.544 | 0.550 | 0.550 | +0.007 |
| W12 | Exhuma | 0.978 | 0.484 | 0.484 | -0.494 |
| W13 | Adolescence | 0.906 | 0.469 | 0.469 | -0.437 |
| W14 | Crash Landing on You | 0.838 | 0.318 | 0.318 | -0.520 |
| W15 | My Name | 0.604 | 0.374 | 0.374 | -0.230 |
| W16 | Squid Game | 0.387 | 0.000 | 0.000 | -0.387 |
| W17 | Stranger Things | 0.922 | 0.528 | 0.528 | -0.393 |
| W18 | Grey's Anatomy | 0.944 | 0.468 | 0.468 | -0.476 |
| W19 | Money Heist | 0.930 | 0.402 | 0.402 | -0.527 |
| W20 | Prison Break | 0.436 | 0.449 | 0.449 | +0.013 |
| W21 | Dragon Ball | 0.898 | 0.791 | 0.791 | -0.107 |
| W22 | Elite | 0.511 | 0.550 | 0.550 | +0.038 |
| W23 | Brave New World | 0.612 | 0.344 | 0.344 | -0.268 |
| W24 | Les Misérables | 0.594 | 0.283 | 0.283 | -0.311 |
| W25 | The Great Gatsby | 0.419 | 0.455 | 0.455 | +0.036 |
| W26 | Daddy-Long-Legs | 0.482 | 0.381 | 0.381 | -0.101 |
| W27 | Two Years' Vacation | 0.881 | 0.822 | 0.822 | -0.059 |
| W28 | Eclipse | 0.991 | 0.873 | 0.873 | -0.117 |
| W29 | Project Hail Mary | 0.793 | 0.689 | 0.689 | -0.104 |
| W30 | The Martian | 0.901 | 0.645 | 0.645 | -0.256 |
N 24가 20보다 낮은 질의 16 / 같음 0 / 높음 4 총 20
W 24가 20보다 낮은 질의 25 / 같음 0 / 높음 5 총 30
25 vs 24 N: 25 낮음 8 높음 2 같음 10

### W05 The Witch: Part 1. The Subversion  (20=0.978, 24=0.000)
 실행20: Kill Boksoon(3) | The Glory(2) | The Villainess(3) | Sympathy for Lady Veng(2) | While You Were Sleepin(1) | My Love from the Star(1) | I'm a Cyborg, But That(0) | Dae Jang Geum(0) | Even If This Love Disa(0) | Deranged(1)
 실행24: Badland Hunters(0) | Train to Busan(0) | Forgotten(0) | Blind(0) | So Won(0) | A Tale of Two Sisters(0) | All of Us Are Dead(0) | Emergency Declaration(0) | 1987: When the Day Com(0) | A Violent Prosecutor(0)

### W04 Bugonia  (20=0.930, 24=0.256)
 실행20: Under the Dome(3) | 3 Body Problem(2) | Independence Day (1996(2) | Don't Look Up(1) | The Fifth Element(2) | The Tommyknockers(3) | Alien: Earth(2) | The Cabin in the Woods(1) | Save the Green Planet!(3) | Contact (1997 American(1)
 실행24: The Maze Runner(0) | Save the Green Planet!(3) | The Fly(1) | Don't Look Up(1) | The Maze Runner(0) | A Nightmare on Elm Str(0) | The Host(1) | Oblivion(1) | Broadchurch(0) | Alien: Earth(2)

### N02 재난으로 인해 소동이 벌어지는 이야기  (20=1.000, 24=0.397)
 실행20: Chernobyl(3) | The Day After Tomorrow(3) | Concrete Utopia(3) | The Martian Chronicles(3) | World War Z(3) | Blindness(3) | Future Boy Conan(3) | The Cabin in the Woods(3) | 2012 (film)(3) | 9-1-1(3)
 실행24: The Book Thief(0) | Blindness(3) | The Help(0) | The Impossible(3) | The Day After Tomorrow(3) | Future Boy Conan(3) | The First Men in the M(0) | The Chronicles of Narn(0) | Cat's Cradle(0) | Bag of Bones(0)

### W19 Money Heist  (20=0.930, 24=0.402)
 실행20: Money Heist: Korea - J(3) | The Italian Job (2003 (3) | Ocean's Twelve(3) | Fast Five(3) | Ocean's Eleven(3) | Reservoir Dogs(3) | Prison Break(3) | Narcos(3) | The Night Manager(1) | Fast X(3)
 실행24: Money Heist: Korea - J(3) | Elite(1) | The Sopranos(0) | Fast Five(3) | Prison Break(3) | Orange Is the New Blac(1) | Numbers(3) | The World Is Not Enoug(0) | Bates Motel(0) | Cat Among the Pigeons(0)

### W14 Crash Landing on You  (20=0.838, 24=0.318)
 실행20: Snowdrop(3) | Hometown Cha-Cha-Cha(1) | Decision to Leave(0) | The Glory(0) | Shiri(3) | The Villainess(0) | Love Untangled(0) | Joint Security Area(3) | Descendants of the Sun(1) | Architecture 101(0)
 실행24: Hometown Cha-Cha-Cha(1) | Reply 1988(0) | Forgotten(0) | Snowdrop(3) | The Legend of the Blue(0) | Money Heist: Korea - J(0) | Signal(0) | The Glory(0) | Dae Jang Geum(0) | Train to Busan(0)
