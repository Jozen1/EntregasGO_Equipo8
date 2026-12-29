from programa import *
from ensayo import dividir
def cerrar():
    D=dividir(datos(out/'base'))
    pat={}
    for r in ['L1','L2']:
        row,_=mejor(D,r)
        pat[r]={k:row[k] for k in ['cip','formatos','secuencia']}
    ejecutar('corregido',correccion=pat)
    D=dividir(datos(out/'corregido'))
    print(D[0].produccion_vendible_cajas)
    for r in P:
        w,rows=mejor(D,r)
        print(w)
if __name__=='__main__':cerrar()
