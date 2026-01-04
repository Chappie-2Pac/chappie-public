# Seed Hosts (FTP, Gopher, HTTPS)

Curated seed lists for Chappie discovery. Use these hosts in
`storage/settings.json` (or CLI flags) to bootstrap FTP/Gopher searches
and to provide HTTPS mirror sources for downloads.

Sources:
- Debian mirror list (https://www.debian.org/mirror/list) for academic mirrors.
- Floodgap gopher directory (gopher://gopher.floodgap.com) for gopher seeds.

Notes:
- FTP servers may require FTPS. Chappie uses plain FTP; remove hosts that
  reject anonymous FTP or require TLS.
- HTTPS list is hostnames only. Use `https://HOST/debian/` as base URL
  (fallback to `http://HOST/debian/` if HTTPS is unavailable).

## FTP seeds (university mirrors, candidates)
- ftp.agh.edu.pl
- ftp.icm.edu.pl
- ftp.jaist.ac.jp
- ftp.kaist.ac.kr
- ftp.linux.edu.lv
- ftp.tku.edu.tw
- ftp.uni-hannover.de
- ftp.uni-kl.de
- ftp.uni-mainz.de
- ftp.uni-sofia.bg
- ftp.uni-stuttgart.de
- ftp.univ-pau.fr
- ftp.yz.yamagata-u.ac.jp

## FTP seeds (public mirrors)
- ftp.debian.org
- ftp.fau.de
- ftp.gnu.org

## Gopher seeds (responsive)
- gopher.floodgap.com
- gopher.quux.org
- gopher.club
- sdf.org

## HTTPS mirror hosts (academic, from Debian mirrors)
- debian.cc.lehigh.edu
- debian.ccns.ncku.edu.tw
- debian.cs.nycu.edu.tw
- debian.csail.mit.edu
- debian.csie.ntu.edu.tw
- debian.mirror.ac.ke
- debian.repo.cure.edu.uy
- debian.uchicago.edu
- debian.univ-tlse2.fr
- debian.unnoba.edu.ar
- debianmirror.una.ac.cr
- depot-debian.univ-reunion.fr
- kebo.pens.ac.id
- miroir.univ-lorraine.fr
- mirror.aarnet.edu.au
- mirror.kku.ac.th
- mirror.lzu.edu.cn
- mirror.nitc.ac.in
- mirror.nju.edu.cn
- mirror.nyist.edu.cn
- mirror.ox.ac.uk
- mirror.pmf.kg.ac.rs
- mirror.siena.edu
- mirror.sjtu.edu.cn
- mirror.unair.ac.id
- mirrors.bfsu.edu.cn
- mirrors.bloomu.edu
- mirrors.hit.edu.cn
- mirrors.jlu.edu.cn
- mirrors.lug.mtu.edu
- mirrors.ocf.berkeley.edu
- mirrors.tuna.tsinghua.edu.cn
- mirrors.upr.edu
- mirrors.ustc.edu.cn
- mirrors.vcea.wsu.edu
- mirrors.zju.edu.cn
- repo.ialab.dsu.edu
