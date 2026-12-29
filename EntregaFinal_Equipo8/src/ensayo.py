from programa import *
def dividir(D):
    s,c,p,o,rate=D
    i='FUN-B15';z=i+'b';q=sum(k[2] for k in o[i]);dur=q/rate[i]
    if p[i]-dur < s.loc[i,'lote_minimo_cajas']/s.loc[i,'tasa_cajas_h']:return D
    s=s.copy();s.loc[z]=s.loc[i]
    p=p.copy();p[z]=p[i]-dur;p[i]=dur
    o=dict(o);o[z]=[];rate=dict(rate);rate[z]=rate[i]
    return s,c,p,o,rate
if __name__=='__main__':
 for folder in [ROOT/'historico',out/'base']:
    D=dividir(datos(folder))
    row,rows=mejor(D,'L2')
    print(row)
    print([ (o['orden'],o['fin']) for o in evalua(D,'L2',row['secuencia'].split(),det=True)[2]])
