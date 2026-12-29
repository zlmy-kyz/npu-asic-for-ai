import klayout.db as k
l=k.Layout(); c=l.create_cell("T"); u=lambda v:int(round(v*1000)); y=l.layer(134,0); m=l.layer(10,0)
B=lambda y,a,b,d,e:c.shapes(y).insert(k.Box(u(a),u(b),u(d),u(e)))
B(y,0,0,6,60); B(y,9,0,11.5,60)            # wide 6 + narrow 2.5, 3 um apart
B(m,30,0,31,20); B(m,31.21,0,31.41,20)     # Metal2: wide 1.0 + narrow 0.2, 0.21 apart (M2.e needs 0.24)
B(m,40,0,41,20); B(m,41.21,0,42.21,20)     # Metal2: both wide
l.write("/runs/tm2.gds")
