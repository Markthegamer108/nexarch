# Engine survey: what the top CCRL engines know, and what Trident may use

Working document. Source: the CCRL 40/15 list (December 2026) and each engine's own repository. Five research
agents are covering the ~120 engines that Trident does not already use as graders (`ENGINES.md` lists the 33
that it does). Rules: **ideas yes, code and weights no** unless their license permits it; published data and
tools only when their license is clear.

## Batch 1: CCRL ranks 2-25

| Engine | Project (language) | License | Key techniques | Published data / networks / tools (license) |
|---|---|---|---|---|
| Triumviratus 8.0 | Tors3/Triumviratus (C++) | GPL-3.0-or-later | Piece-count *mixture of experts* on the input layer ("Consilium": 4 HalfKA experts by piece count); passed-pawn input block; per-expert corrections; "surprise rule" time management; SPSA | Networks + full recipes — GPL-3.0; test PGNs — none stated |
| Reckless 0.9.0 | codedeliveryservice/Reckless (Rust) | AGPL-3.0 | Threat-based multi-layer NNUE (Bullet); NUMA-aware SMP; MultiPV | nnue-training repo (trainers, data pipeline) — GPL-3.0; no nets/data published |
| PlentyChess 7.0.0 | Yoshie2000/PlentyChess (C++) | GPL-3.0 | Efficiently-updatable **threat inputs**; pawn-pair inputs; fractional depth in heuristics; shared correction histories; NUMA | PlentyNetworks — GPL-3.0; data not published |
| pawnocchio 2.0.1 | JonathanHallstrom/pawnocchio (Zig) | GPL-3.0 (assets CC-BY-ND-4.0) | Invented the **pawn-pair input block** (now Stockfish's PP_3Wide); self-play + MCTS data; runtime SIMD NNUE | pawnocchio-nets — no license stated |
| Gaia 4.4.3 | jromang/gaiachess (Rust) | GPL-3.0-or-later | 32 output stacks by piece count + queens; threat features updated from the played move (+6% NPS); all 209 search params retuned jointly; NUMA; embedded DTM tables | Networks shipped with the GPL engine |
| Coda 0.9.4 | adamtwiss/coda (Rust) | GPL-3.0-or-later | From-scratch threat NNUE (16 HalfKA buckets + ~67k threat features); narrow dual-activation L1; material-bucketed output heads; L1 penalty on FT activations; margin-aware LMP | datagen + Bullet converters — GPL-3.0; nets in GPL release assets |
| Integral v8 | aronpetko/integral (C++) | **none stated** | Threat + pawn-pair + 50-move-rule inputs; 16 factorized king buckets, 16→32→1, 8 output buckets; SMP; Syzygy-guided datagen; SPSA under SMP | HF `aronpetkovski/integral-datasets` — **MIT**; nets embedded (unlicensed) |
| Cinder 0.6.1 | brunocodutra/cinder (Rust) | GPL-3.0 | Threat inputs and pawn-pawn inputs; vectorised movegen; better mate finding | Nets embedded; trained with Bullet on Lc0 data (ODbL) |
| Hobbes 4.0 | kelseyde/hobbes-chess-engine (Rust) | **MIT** | **Cuckoo-based correction history** (introduced here); factorized LMR; 4-ply continuation history; pawn-pair inputs; self-play 80/20 standard/DFRC | hobbes-networks — no license stated (code is MIT) |
| Obsidian 16.0 | gab8192/Obsidian (C++) | GPL-3.0 | Lc0-data NNUE trained with Bullet; very fast search | Net embedded; no data/tools |
| Alexandria 9.0.0 | PGG106/Alexandria (C++) | GPL-3.0 | Multilayer net; material-based eval scaling; WDL-skipped training; pinned-aware SEE; draw-score randomisation | Alexandria-networks, Primer — no license stated |
| Stormphrax 8.0.0 | Ciekce/Stormphrax (C++) | GPL-3.0-or-later | Zero-knowledge (self-play only) data policy; threat + pawn-pawn inputs; Chess960-first; strict UCI limit handling | Nets embedded; no data published |
| Viridithas 20.0.0 | cosmobobak/viridithas (Rust) | v20.0.0 **MIT** (master now AGPL) | Threat + pawn-pawn inputs; eval-difference history updates; UCI extensions; activation-function research (asteri.sm) | viridithas-networks — **CC0-1.0** |
| Caissa 2.0 | Witek902/Caissa (C++) | **MIT** | Correction history (author states it introduced it); CUDA trainer with input factorizer, cosine LR, checkpoint/resume; multilayer net; 32 king buckets; self-play data | Caissa-Nets — **MIT**; trainer + self-play — MIT |
| Astra 7.0 | h1me01/Astra (C++) | GPL-3.0 | Zero-knowledge bootstrap (21 successive nets); ~12B self-play positions; Sorei trainer | HF `h1me01/astra-selfplay` (~12B) — **MIT** |
| Berserk 14 | jhonnold/berserk (C) | GPL-3.0-or-later | Threat inputs (60,144) + pairwise activation; 8 output buckets; 16 mirrored king buckets; very fast C | Net embedded; no data |
| Tarnished 6.0 | Bobingstern/Tarnished (C++) | GPL-3.0 | Multilayer dual-activation net; static-eval correction history (pawn/non-pawn/major/minor/conthist); factorized LMR; relabelling from a larger own net; 22B positions | tarnished-nets — no license stated |
| Halogen 16 | KierenP/Halogen (C++) | GPL-3.0 | Temporal-difference net training; 4-ply conthist; RFP scaled by threats; TT prefetch in qsearch; randomised draw scores | Nets in GPL repo; no data |
| Quanticade Cronus 3.0 | Quanticade/Quanticade (C) | GPL-3.0 | Multi-layer NNUE on Lc0 data; aggressive singular extensions; 13 mirrored king buckets; correction history | Nets embedded; no data |
| Clover 9.0 | lucametehau/CloverEngine (C++) | GPL-3.0 | Input-bucket factoriser; 7 king buckets from king-square distribution; mixed 5k/20k-node data + DFRC | Net in GPL repo; no data |
| PZChessBot 7.1 | kevlu8/PZChessBot (C++) | AGPL-3.0 | Pairwise net (768×12hm→1280)×2 →(16→32→1)×8; zero-knowledge self-play; Syzygy DTZ; SPSA | PZChessBot-Networks — no license stated |
| Raphael 4.2 | Orbital-Web/Raphael (C++) | AGPL-3.0 | Threat inputs with weight prefetching; upcoming-cycle detection; "corrplexity" in LDS margin; shared corrhist; fractional depth | Net embedded; no data |
| Horsie 1.1 | liamt19/Horsie (C++) | GPL-3.0 | 1:1 C#→C++ port of Lizard: +26 Elo at STC from the language change alone | Horsie-networks — no license stated |
| Devre 7.0 | OmerFarukTutkun/Devre (C++) | GPL-3.0 | 13,776 inputs (king-bucketed PSQT + pawn pairs) →1024, 12 king buckets, 8 output buckets; extended corrhist + pawn history; TM from best-move stability; all evasions in qsearch | Nets embedded; CUDA trainer (license not stated) |

## Batch 2: CCRL ranks 51-100 (first half)

| Engine | Project (language) | License | Key techniques | Published data / networks / tools |
|---|---|---|---|---|
| Cataphract 1.5.1 | masceron/Cataphract (C++) | **MIT** | Full correction-history stack (pawn, non-pawn, continuation, major piece); singular + multicut + negative extensions; SPSA over random time controls | `net.bin` — **MIT** |
| Clarity 7.2.0 | Vast342/Clarity (C++) | GPL-3.0 | Incremental move sorting; singular/multicut/double/negative extensions; qsearch capture history | `network.txt` — GPL-3.0 |
| Pseudo 1.1 | no public project found | none | not verifiable | none |
| Heimdall 1.5.2 | nocturn9x/heimdall (Nim) | **Apache-2.0** | Threat-input NNUE with pairwise reduction; 16 input / 8 output buckets, dual-activation middle; portable builds | networks submodule — **CC BY-SA 4.0** |
| Spaghet BologNNese 1.0 | yl25946/spaghet (C++) | GPL-3.0 | NNUE distilled from Lc0 data relabelled by a Stockfish net; Bullet training | none |
| Koivisto 9.0 | Luecx/Koivisto (C++) | GPL-3.0 | Threat history (credited to Seer, ~+5 Elo); asymmetric king-king PSQT; Lazy SMP | none separately |
| Peacekeeper 3.01 | Sazgr/peacekeeper (C++) | GPL-3.0 | 768→512×2 net, 6 king buckets, SCReLU; Lc0-relabelled standard+DFRC data; best-move-stability TM | none |
| Fire 9.3 | FireFather/fire (C++) | GPL-3.0 | HalfKP 256×2-32-32 with dirty-piece accumulators; per-ply time-management importance model; high-NPS SMP | `fire-10.nnue` — GPL-3.0 |
| Elixir 3.0 | ArjunBasandrai/elixir-chess-engine (C++) | GPL-3.0 | 8 material output buckets; 3.3B-position training set; Texel-tuned HCE heritage | `nnue.bin` — GPL-3.0 |
| Ynode 0234 | OrhanOzturk77/Ynode (C++) | none stated | Input-bucket caching; frequent self-play-tuned releases | none usable |
| SlowChess Blitz 2.9 | 3dkingdoms.com (C++) | proprietary | Own neural-net evaluation; very fast search; blitz tuning | none |
| Zangdar 5.00.02 | Carbecq/Zangdar (C++23) | **MIT** | Hindsight NMP and hindsight LMR; correction history with gravity; threat-indexed capture history | net embedded; data not published |
| Prune 4.0.1 | tgirolami09/Prune (C++) | **MIT** | Fractional depth; singular/double/negative/cutnode extensions; four correction-history types; dual-activation head; 2k-iteration SPSA | data on request |
| Cwtch 7.1 | op12no2/cwtch (C) | GPL-3.0 | Deliberately simple full-width PVS with a strong NNUE; datagen and Bullet recipe; runtime VNNI/AVX2 dispatch | `quantised.bin`, datagen, recipe — GPL-3.0 |
| Avalanche 5.0.0 | SnowballSH/Avalanche (Zig) | GPL-3.0-only | Input/output buckets, multi-layer head; NUMA-aware thread pool; documented datagen and net formats | nets + docs — GPL-3.0-only |
| SSSimpler 2.0.0 | Kirill020708/SSSimpler (C++) | GPL-3.0 | 768×8hm→1024, dual-activation head, 8 output buckets; entirely self-play data | net + datagen — GPL-3.0 |
| Eleanor 4.1 | rektdie/Eleanor (C++) | **MIT** | 1536-wide perspective net, 8 input + 8 output buckets, horizontal mirror; self-play from a simple HCE; `nnue` introspection command | `nnue.bin` — **MIT** |
| Texel 1.12 | peterosterlund2/texel (C++) | GPL-3.0 | Texel tuning method (logistic parameter fitting); opening-book construction; NNUE training code | `texelutil`, `torchutil` — GPL-3.0 |
| Minic 3.41 | tryingsomestuff/Minic (C++) | GPL-3.0 | Seer-derived NNUE with own PyTorch training; Texel-tuned HCE; DFRC training | NNUE-Nets — GPL-3.0 |
| Thrawn 3.3 | feftywacky/Thrawn (C++) | none stated | Own NNUE trainer/export pipeline | nets — no license |
| Black Marlin 9.0 | jnlt3/blackmarlin (Rust) | GPL-3.0 | IIR even with a TT move; low-depth singular probe from static eval (no multicut); LTC-tuned search | Marlinflow trainer — no license file |
| Calvin 6.1.1 | kelseyde/calvin-chess-engine (Java) | **MIT** | Strongest Java engine; Java Vector SIMD; Bullet-trained NNUE; FRC/DFRC; well documented | net — **MIT** |
| Bread 4.0.0 | Nonlinear2/Bread-Engine (C++) | GPL-3.0 | Zero-knowledge self-play net; 768×8 king buckets, 1536-wide; minimax search | nets — GPL-3.0 |
| Ruthorin 1.9.9 | themreKalkan/Ruthorin-Chess (Rust) | closed source; nets attribution-licensed | SFNNv6 net self-trained on Lc0 T60-T80; king-safety in qsearch ordering | nets usable **with attribution**, not OSI/MIT |
| Superultra 2.0 | A1exL1ang/Superultra (C++) | GPL-3.0 | 10 king + 8 output buckets; own C++ CPU trainer for binpacks; 3B positions | NNUE-Trainer — GPL-3.0 |

## Batch 3: CCRL ranks 76-100

| Engine | Project (language) | License | Key techniques | Published data / networks |
|---|---|---|---|---|
| Trinity 1.0.0 | ayman803/trinity (Rust) | GPL-3.0-or-later | 768×8 king buckets → 1024×2 → 8 outputs, SCReLU; 3.65B Leela positions; correction history | net + trainer GPL; Lc0 data ODbL |
| Caipora 3.8 | ComputecOrg/caipora (Rust) | GPL-3.0-or-later | 768×8 → 1024×2 → 8; singular extensions; threat-aware quiet history; non-pawn/continuation corrections; best-move-stability TM | net + trainer GPL; **public Elo ledger of every patch** |
| Zoomies 5.2 | CodeAdopter/Zoomies (C#) | none stated | Single-perspective net, 8 king buckets → 1024, 16 output buckets; **100B distillation** + 1.3B self-play | none usable |
| Altair 7.0.0 | Alex2262/AltairChessEngine (C++20) | **MIT** | 768×5 king buckets → 1536×2 → 8 material outputs; 3.1B original FENs incl. DFRC; capture/continuation history | **net + code MIT** |
| pawn 4.0 | ruicoelhopedro/pawn (C++) | GPL-3.0 | Shallow 768→256 net, 4 material outputs; low-depth self-play datagen | net + datagen GPL |
| Carp 3.0.0 | dede1751/carp (Rust) | GPL-3.0 | (768→1024)×2 Bullet net; self-play datagen; singular extensions | net + datagen GPL |
| Winter 4.0 | rosenthj/Winter (C++) | GPL-3.0 | Small quantized net; clustering methods; WDL contempt/Armageddon | `.qbin` + eval generator GPL |
| Tucano 12.00 | alcides-schulz/Tucano (C) | GPL-3.0 | NNUE with incremental updates; own trainer | TucanoNets — no license |
| Eonego 0.1.0 | repo gone (F#) | none | no public docs | none |
| Gyatso 1.6.0 | GyatsoYT/GyatsoChess (Nim) | GPL-3.0 | 768→1024 SCReLU; **threat-aware history indexed by attacked flags**; TT-hit history bonus; double/negative extensions; bmFrac + stability TM | net + datagen GPL |
| clrsrc 1.4.0 | clrsrc/clrsrc (Rust) | GPL-3.0-or-later | 16 king buckets, 8 outputs; **uncertainty head drives time management**; Finny cache; SF rescore datagen | net + book + datagen GPL |
| Patricia 5.1 | Adam-Kulju/Patricia (C++) | **MIT** | Aggressive filtered retraining; **multi-net set switched by material/eval**; filters 1-11, tiered sacrifice filter; tablebases | nets + filters **MIT**; Kaggle v2/v5/v7, middlegame+endgame, moar-patricia-data — **MIT**; raw Willow unknown |
| Sirius 9.0 | mcthouacbb/Sirius (C++20) | none stated | HCE + Texel tuning; singular/multicut/double/negative; static-eval corrections; best-move/node TM | none |
| SimpleChess 3.5.0 | LinkLikesLattes/SimpleChess (C++20) | GPL-3.0 | **HalfKAv2_hm + threat + pawn-pair features (72,048/side) at 512 wide**, int8 SIMD, 8 piece-count stacks; RL self-play | net + code GPL |
| Serendipity 1.0 | xu-shawn/Serendipity (Java) | AGPL-3.0 | Lc0-data net via Bullet; 10-byte TT; 1/2/4/6-ply conthist; 1-ply PV / 2-ply non-PV singular extensions | net + code AGPL |
| Strong Malt 2.0 | rebel7775.wixsite.com | none (freeware) | CSTAL search + Rebel net; 1.2B positions from 16M depth-6 games | none |
| Wasp 6.50 | waspchess.com (C) | MIT | Hand-tuned C search; Syzygy; Chess960 | binaries MIT; no source |
| Ursus 1.1.0 | zchown/Ursus (Zig) | AGPL-3.0 | Bullet net; FRC/DFRC; datagen | net + datagen AGPL |
| Oxide 3.0.0 | Miguevrgo/Oxide (Rust) | MIT | Simple alpha-beta; obstruction-difference movegen; Lc0-data Bullet net | net + code MIT |
| akimbo 1.0.0 | jw1912/akimbo (Rust) | MIT | Self-play through 1.0; **own Bullet trainer**; Lazy SMP; Chess960 | net + code + Bullet MIT |
| Turbulence 0.0.8 | ksw0518/Turbulence_v4 (C++20) | none stated | NNUE since 0.0.6; OpenBench SPRT | none |
| Quirky 3.0 | Wind-Eagle/Quirky (C++20) | GPL-3.0 | minimal heuristics; 768→512×2→16→32→1; self-play + Stockfish WDL labels | datasets no license |
| Rodent V 1.2 | nescitus/Rodent-V (Go) | GPL-3.0 | 768×4hm→768×2→1×8; HCE/NNUE blend; personality files; 2.1B positions | nets/books GPL |
| Equisetum 1.0 | justNo4b/Equisetum (C++11) | GPL-3.0 | simple 768-1024×2→1 net; self-play + human high-bias positions | net + code GPL |
| Dragon of MORS 0.2.0 | TMagnusN/mors (C++23) | AGPL-3.0 | Two-scale net: 10,240→768 coarse + 22,528→256 fine, 64 output buckets; check-aware qsearch | net + code AGPL |

## Batch 4: CCRL ranks 26-50

| Engine | Project (language) | License | Key techniques | Published data / networks |
|---|---|---|---|---|
| Crownd 1.0 | thomashuijbregts/Crownd (C++) | GPL-3.0 | HalfKA-hm, 32 king buckets + threat features (75,202 inputs); AVX-512/VNNI inference; stability reductions; correction history | net in releases; GPL |
| Ginkgo 5.40 | private (Frank Schneider) | proprietary | classical HCE; PVS/aspiration/LMR; no singular extensions; inside Fritz 18-20 | none |
| Icarus 1.1.1 | Sp00ph/icarus (Rust) | AGPL-3.0 | self-play-only Bullet net; **threat-bucketed quiet history**; singular/double/negative extensions, multicut; pawn/minor/major/non-pawn corrections | nets repo: no license |
| Igel 3.7.0 | vshcherbyna/igel (C++) | GPL-3.0 | HalfKAv2_hm **+ full threats** (22,528+60,144→1024), 32 king buckets, 8 output buckets; OpenBench tuning | net in releases; GPL |
| ZigQueen 6.6.0 | stierms/zigqueen (Zig) | GPL-3.0-or-later | 32 mirrored king buckets; split-width 1536 FT (threats + pawn pairs + HalfKA); QAT 140 MB net; explicit licence audit | net + trainer GPL |
| Starzix 6.0 | zzzzz151/Starzix (C++) | **WTFPL** | compact (768×2×6→1536)×2→1 mirrored net on Lc0 data; fail-soft PVS | **net + engine WTFPL**; Starway trainer no license |
| Lizard 11.2 | liamt19/Lizard (C#) | **MIT** | large multi-layer (768×14→2048)×2→(16→32→1)×8, ~6.6B positions; Bullet | lizard-nets: no license stated |
| Uralochka 3.42a | FreemanZlat/Uralochka3 (C++) | GPL-3.0 | king-area inputs, pairwise multiplication, 6 material buckets; 28B self-generated positions | data not published; trainer GPL |
| Ethereal 14.25 | AndyGrant/Ethereal (C) | GPL-3.0 ≤14.00; 14.25 net proprietary | singular extensions; complexity-based eval adjustment; OpenBench | OpenBench + NNTrainer GPL; no public nets |
| Booot 7.4 | booot76/Booot-chess-engine (Pascal) | none stated | rotated bitboards; PVS with IIR/LMP; own NNUE | net in unlicensed repo |
| Ravager 3.0 | erensh27/Ravager (C11) | AGPL-3.0; **net CC0** | five-class correction history; threat-aware history; triple extensions/multicut; adaptive ProbCut; stability TM | **net CC0** |
| Peras 3.6.0 | FirePlank/Peras (Rust) | GPL-3.0 | threat + pawn-pair net, 1024 wide, 8 buckets; correction history; stability-adaptive TM | Peras-networks: no license |
| Titan 1.1.0 | jeff-pow/Titan (Rust) | GPL-3.0 | minimal Bullet net on Lc0 data; AVX-512 path | net in GPL repo |
| Seer 2.8.0 | connormcmonigle/seer-nnue (C++) | GPL-3.0 | WDL-output net from 6-man Syzygy retrograde (no human games); lockless TT; history extensions | weights downloadable; no explicit license |
| Arasan 25.2 | jdart1/arasan-chess (C++) | **MIT** (GUI extra terms) | own NNUE; magic bitboards; UCI+CECP; long-running test/book infrastructure | **net + opening book explicitly MIT** |
| Chess System Tal 2.00 | ChrisWhittington/... (C++) | freeware, no license | **two style nets: Elo vs Tal-style EAS**; attacking metric | none |
| Renegade 1.2.0 | pkrisz99/Renegade (C++) | **MIT** | 8.4B self-play positions; (768×14hm→1600)×2→1×8, ~17.2M params; readable from-scratch C++ | **Kaggle 8.4B dataset CC0**; net in MIT repo |
| Tcheran 12.0 | tcheran-chess/tcheran (Rust) | AGPL-3.0 | multi-layer (768×8hm→1024)×2→(16→32→1)×8; fully self-play | dataset no license |
| Rebel 16.3 | rebel7775.wixsite.com/rebel | freeware; 14.1 source GPL | **NNUE style nets (Tal/EAS)**; CST-derived code; Noomen book | 14.1 source + nets GPL; 16.3 none |
| Minke 7.0.0 | enfmarinho/Minke (C++) | GPL-3.0 | (768×16hm→1280pw)×2→(16×2→32→1)×8 from random init on self-generated data; correction history | nets: no license |
| Velvet 8.1.1 | mhonert/velvet-chess (Rust) | GPL-3.0 | **two embedded style nets (Normal/Risky)**; UCI_Elo 1225-3000; Lazy SMP | nets + trainer GPL |
| JustBot 0.5.0 | HasanFakih21/JustBot (Rust) | AGPL-3.0 | 16 input / 8 output buckets, 1024→16→32; AVX2/AVX-512 kernels | net in AGPL repo |
| Revenge 4.0 | revengechess.com (C++) | freeware | pure NNUE; 2048 threads; 100 skill levels; Syzygy 7-man | none |
| rofChade 3.1 | rofchade.nl (C++) | freeware | PeSTO PST-only evaluation; Texel tuning; Lazy SMP; NNUE since 3.x | PeSTO values no license |
| Motor 0.9.0 | martinnovaak/motor (C++20) | none stated | (768×8→1536)×2→1 Bullet net; kindergarten bitboards; OpenBench | net in unlicensed repo |

## Usable material: an MIT engine's legal toolbox

These are the published data, networks and tools whose license clearly permits use by Trident (MIT).

| Item | What it is | License |
|---|---|---|
| **Renegade self-play dataset** | 8.4B positions (Kaggle) | **CC0** |
| Renegade engine | readable from-scratch C++, 17.2M-param multi-layer net | MIT |
| Arasan NNUE + book | top-tier net and opening book, explicitly covered by the repo LICENSE | MIT |
| Starzix net + engine | compact mirrored net close to our architecture | WTFPL |
| Ravager net | embedded NNUE weights | **CC0** |
| Viridithas nets | network weights | **CC0-1.0** |
| Caissa nets + trainer + self-play | CUDA trainer with input factorizer | MIT |
| Integral self-play datasets | Hugging Face | MIT |
| Astra self-play | ~12B positions (Hugging Face) | MIT |
| Cataphract net | weights | MIT |
| Eleanor net | 1536-wide, 8+8 buckets | MIT |
| Altair net + code | 5 king buckets, 1536 wide, 8 material outputs | MIT |
| Calvin net | Bullet-trained Java engine's net | MIT |
| akimbo / Bullet trainer | the trainer most top engines use | MIT |
| Oxide net | Lc0-data Bullet net | MIT |
| Patricia data, filters, nets | v2/v5/v7, middlegame+endgame, moar; filter 11 style tiers; multi-net by material/eval | MIT |

GPL/AGPL weights and unlicensed net repos are **ideas only**, never files to copy: Triumviratus, PlentyChess,
Reckless, Berserk, Obsidian, Tarnished, Igel, ZigQueen, Lizard-nets, Peras-networks, MinkeNets, Icarus-nets,
Alexandria-networks, pawnocchio-nets, hobbes-networks, PZChessBot-Networks, Horsie-networks, Gaia.

## Style switching is a solved pattern at the top

Several engines ship more than one evaluation and choose between them: Patricia 5.1 (multi-net by
material/eval), Velvet (Normal/Risky), Chess System Tal 2.00 (Elo vs Tal/EAS), Rebel (Tal/EAS nets), Gaia
(32 output stacks by material). That is exactly the shape of "play aggressively when needed": the strength
net stays the default, and a style net (the Patricia fine-tune now training) is selected by a UCI option or
by whether the opponent is human. Patricia's tiered sacrifice filter (filter 11) is the most suitable
selection rule for such a style set.

## Batch 5: CCRL ranks 101-166

Compact: engine (license) — published assets worth noting.

| Engine | License | Note |
|---|---|---|
| Sykora 4.0 | **MIT** | Threat-aware, factorised king-bucketed net (10 buckets, H=1024, full_threats_v1, pairwise pooling, 8 material heads); **MIT net + gensfen/Bullet pipeline** |
| Sapling 1.2.7 | **Apache-2.0** | SCReLU net, 4 input buckets, 1024 wide, 8 output buckets; **MIT-compatible datagen + net** |
| Lambergar 1.5 | **MIT** | Threat-aware quiet history; correction history; singular extensions; **MIT PyTorch trainer** |
| Leorik 3.2 | **MIT** | History-corrected net, 5 input + 8 output buckets, ~6B Bullet positions; **MIT net + training configs** |
| Zahak 10.0 | **MIT** | Net + training guide |
| Tunguska 2.2 | **MIT** | Net, ~1B FENs, SPSA tuning |
| Ember 1.4.0, Panda 2.0, Midnight 9, Illumina 3.0, Willow 4.0 | **MIT** | Nets in repo; Midnight has a very fast movegen |
| Iris 2.0 | **Apache-2.0** | Net in repo |
| Kociolek 2.3 | none stated | **Root policy network** for move ordering, LMR and time management (idea only) |
| Rose, StockDory, Pea, Smallbrain, Marvin, Stash, Xiphos, Weiss, Counter, Mantissa, BlackCore, Rice, NGN, Molybdenum, Weiawaga, Jackal, CeylonDemon, Arcanum, Prelude, Combusken, Clockwork, Mythos, Schoenemann, Crustik, Bitfox, Endspiel | GPL/AGPL | Ideas only |
| Yukari | Prosperity (non-commercial) | Not reusable |
| Lc0 nets | no explicit net license | Do not vendor |

## Final plan

Assembled from all five batches, ordered by value per unit of work. "Free" means laptop CPU only.

### Phase 0: finish the free search work (now; weeks; expected +20..40 vs today)

1. Finish SPSA (`../spsa/run1-g5/`), then validate tuned values at 10+0.1 before adopting.
2. **Full correction-history stack** (Cataphract, Hobbes, Lambergar, Viridithas, Raphael): pawn, non-pawn,
   minor, major, continuation and previous-move corrections with gravity; eval-difference updates; cuckoo keys.
   Cataphract's release notes report ~54 Elo from repairing a broken implementation; ours is pawn-only.
3. **Threat-aware quiet history** (Gyatso, Icarus, Lambergar): index history by whether the from/to squares
   are attacked.
4. **Fractional depth, factorized LMR, negative/double/multicut extensions** (PlentyChess, Prune, Zangdar,
   Tarnished, Sapling).
5. **Time management for 10+0.1** (Devre, Gyatso, Fire, Triumviratus, clrsrc, Ravager): best-move stability,
   node-fraction scaling, per-ply importance, and not cutting time when the eval is rising.
6. Root policy network for ordering/LMR/time (Kociolek, idea only).

### Phase 1: modern small net at the same speed (free CPU training or ~$5 GPU; weeks; expected +40..100)

Keep hidden 1024 and Gen-4-speed inference, add the features that pay per byte:
**pawn-pair inputs** (pawnocchio), **efficiently-updatable threat inputs** (PlentyChess, Stormphrax,
Viridithas, Berserk), **16 mirrored king buckets** with input-bucket caching (Crownd, Icarus) and **8
material output buckets**. Train with Bullet (MIT) or our trainer on **Renegade's 8.4B CC0 self-play** plus
Astra's 12B MIT positions and our own data. Add **int8/SIMD inference** (SimpleChess, Crownd, JustBot) so
the larger feature set keeps NPS. This is the Sykora/Sapling/Lambergar architecture, all MIT/Apache-2.0.

### Phase 2: the full modern net (GPU, ~$50..300; months; expected −50..−150 to Stockfish)

Multi-layer net with threat + pawn-pair + king-bucket inputs, 16-32 buckets, 8 material outputs, trained on
several billion CC0/MIT positions with a proper LR schedule; **distil from strong permissive teachers**
(Arasan MIT, Starzix WTFPL, Ravager CC0, Renegade MIT) the way Zoomies distils from a 100B-position teacher.
Keep inference fast with int8 SIMD, bucket caching and lazy accumulators.

### Phase 3: style and testing at scale

- **Patricia is excluded** (owner decision 2026-12-06 after its style fine-tune lost 83 Elo with no meaningful
  style gain; see `../style-eval/README.md`). Aggression is delivered by the gambit book or an opening
  repertoire instead of a style network.
- Grow the grading panel with the new engines found here, selected for complementary style (Tal-style nets
  from Chess System Tal/Rebel, human-like Maia, defensive ShashChess) rather than raw Elo.
- **SPSA over randomised time controls** (Cataphract's discipline) so tuned values survive real games, and
  SPRT at 10+0.1 for every promotion.

### Guardrails

Everything in the "usable material" table is MIT/CC0/WTFPL/Apache-2.0 and stays legal for an MIT engine with
attribution. GPL/AGPL engines contribute **ideas only**; their code, weights and data never enter the tree.
Unlicensed net repositories (hobbes, pawnocchio, tarnished, Lizard, Peras, Minke, Icarus, Alexandria,
PZChessBot, Horsie, Gaia) are not reused as files. No holdout data is used for training or selection.

## What to adopt, in priority order (batch 1)

1. **Efficiently-updatable threat inputs.** The biggest remaining evaluation upgrade at the top; table stakes
   at ~3640. Reimplement attacker→target feature pairs with incremental updates and measure the NPS cost.
2. **Piece-count experts on the input layer** (Triumviratus). Only one expert is active per position, so a small
   net gets 4-8x the input weights at ~one expert's cost — ideal for Trident's compact net.
3. **Pawn-pair input block** (pawnocchio). 4,560 inputs, cheap updates, the best Elo-per-byte/NPS addition.
4. **Correction-history stack**: cuckoo-keyed corrhist (Hobbes), eval-difference updates (Viridithas),
   corrplexity in the LDS margin (Raphael), pawn history + 4-ply conthist (Devre, Hobbes). No retraining needed.
5. **Fractional depth, factorized LMR, negative/double extensions** (PlentyChess, Tarnished, Hobbes, Coda).
6. **Time management for 10+0.1**: best-move stability and node-fraction scaling (Devre), the "surprise rule"
   (Triumviratus), not cutting time when the eval is rising (Coda).
7. **Legally reusable assets for an MIT engine**: Viridithas nets (**CC0-1.0**), Caissa nets + CUDA trainer
   (**MIT**), Integral self-play datasets (**MIT**, HF), Astra self-play ~12B positions (**MIT**, HF).
   These give an MIT engine a legal bootstrap and eval targets; GPL/AGPL weights and unlicensed net repos are
   ideas only, never files to copy.
8. **Measurement discipline**: SPRT gating, fixed-node screening (~30k nodes/move), SPSA under the same SMP
   conditions, speed patches judged at an identical search tree, ablations through the real update path.
