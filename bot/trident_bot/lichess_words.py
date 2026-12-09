"""Lichess's own lists of flagged chat words, English and "critical", copied verbatim from
lichess-org/lila (AGPL-3.0), modules/shutup/src/main/Dictionary.scala. Lichess counts these words in
a player's chat and can mute or report the account for them; wordfilter.py matches them the way
lila's Analyser.scala does. Refresh by copying the two blocks again from that file.
"""

EN = r"""
(burn|d[i\|\\]e|rot) [i\|\\]n hel+
(f++|ph)(u++|e++|a++)c?k(er|r|y?o?u|k|t|ing?|ign|en|tard?|face|of+|e?d|)
go to hel+
(k[il]+|hang|ne[ck]+|unalive) my ?self
[ck]um(shot|)
[ck]unt(ing|)
abortion
adol(f|ph)
afraid
anal(plug|se[ckx]+|)
anus
ape
arse(hole|wipe|)
ass+
as+(hole|fag)
autist(ic|)
au[cs]+hw[i\|\\]tz
bastard?
be[ea]++t?ch
b([i\|\\]y?t?|t)ch
blow(job|)
blumpkin
bol+o[ck]+
bomb (yo)?ur?(self)?
boner
boo+b
bozo
brain(dea?d|les+)
buffoon
bug+er
bu[ck]+ake
bul+sh[i\|\\]t
cancer
che[ae]+t(ing|e[dr]+|)
chess(|-|_)bot(.?com)?
ch[i\|\\][ck]+en
ch[i\|\\]nk
ch[i\|\\]t+(ing|e[dr])
cl[i\|\\]t(oris|)
clown
co[ck]+(su[ck]+(er|ing)|)
condom
coo+n
coward?
cr[i\|\\]p+le
cry(baby|ing|)
cu[ck]+(old|)
cun+(ilingu|t)
di[ck]+(head|face|su[ck]+er|)
dildo
dog+ystyle
dogshit
douche(bag|)
downsie?
dumb(as+|)
dyke
eng[i\|\\]ne
foresk[i\|\\]n
fu*+[ck]+(e+[dr]+|t|ing?|ign|tard?|face|of+|y?o?u|)
gangbang(e?d|)
gay
go (and )?bomb
gobsh[i\|\\]te?
gook
gypo
gypsy
handjob
hitler++
hom+o(se[ckx]+ual|)
honkey
hooker
horny
humping
[iİ]diot
incest
jerk
jiz+(um|)
k[il]+ (you|u)
labia
lamer?
lesbo
lo++ser++
mag+ot
masturbat(e?[dr]+|ion|ing|)
mf\b
m[i\|\\]lf
molest(e?[dr]+|ing|)
mong
monkey
mor+on+
mother(fu[ck]+(er|)|)
mthrf[ck]+r
murder (you|u)
na+z[i\|\\]+
(ne|)gro[i\|\\]*d
n[ei]?gro?
[nv][i\|\\]*g+[ae]+[hr]?
nonce
noo++b
nutsa[ck]+
pa?edo((f|ph)ile|)
pajeet
paki
pathetic
pa?ederast
pe*nis?
p[i\|\\]g
pimp
pis+
poo+f(ter|)
poo+n
poo++p(face|)
po?rn(hub|)
pos\b
pr[i\|\\][ck]+
prost[i\|\\]tute
punani
pu?s+([i\|\\]|y|[i\|\\]e|)
que+r
rap[i\|\\]st
rat\b
rect(al|um)
retard(ed|)
r[i\|\\]mjob
run
sandbag+(e[dr]+|ing|)
scared?
schlong
screw(e?d|)
scrotum
scum(bag|)
semen
se([ck]+s|x)
shagg?(e?d|)
she?male
sh[i\|\\]?t(z|e|y|ty|bag|)
sis+y
s[ck]ank
slag
slave
slut
spastic
spaz
sperm
sp[i\|\\][ck]+
spooge
spunk
smurf+(e?[dr]+|ing|)
stfu
stupid
subhuman
su[i\|\\]c[i\|\\]ded?
su[ck]+er
su[ck]+(e?d|) m[ey]
sybau
ter+or[i\|\\]st
tit+(ies|y|)(fu[ck]+(er|)|)
tos+er
tran+(y|ie)
trash
turd
twat
unalive (you|u)
vag
vag[i\|\\]?n(a|al|)
vibrator
vulva
w?hore
wan[ck]+(er|)
we+a+k
wetba[ck]+
wog
(you|u) su[ck]+(e?d|)
"""

CRITICAL = r"""
(die|burn)s? irl
(f|ph)a++g+([oi]+t|t|)
(gets?|from|of|by|on|wish|(yo)?u) cancer
(go(es|s)?|pl(ea)?[sz]e?) (a?nd)? ?(die|burn|sui?ci?de?)
(ho?pe|wish)(es|s)? ((yo?)?[uy](r (fami?l[yi]|dad|m[ou]m|mother)s?)?( and )?)++ (die?|burn)
(k[il]+|hang|ne[ck]+|murder|una?live?)s? ?(yo?)?[uyi]r? ?(self|fami?l[yi]|m[ou]m|(fa|mo)ther(fucker)?)
cancers? (for|to)
gas+ the
g?kys+
gets? (bombed|shot)
(k+ ?y+ ?s+)+
(l|1|ı|\|)<ys
n[i\|\\]g+e?r
rap(ed?|e?ing)
rope\b
su?bhu?ma?n
suic[ií]date
"""
