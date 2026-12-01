import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import StreamingResponse
from io import BytesIO
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import hashlib
import base64
import requests
from typing import Optional
from pydantic import BaseModel
from typing import Optional


GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_OWNER = os.getenv("GITHUB_OWNER")
GITHUB_REPO = os.getenv("GITHUB_REPO")
GITHUB_FILE = os.getenv("GITHUB_FILE")
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main")


def github_url():
    return (
        f"https://api.github.com/repos/"
        f"{GITHUB_OWNER}/{GITHUB_REPO}/contents/{GITHUB_FILE}"
    )


def get_csv():
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }

    params = {
        "ref": GITHUB_BRANCH
    }

    response = requests.get(
        github_url(),
        headers=headers,
        params=params
    )

    if response.status_code != 200:
        raise HTTPException(
            status_code=500,
            detail=f"No fue posible obtener el CSV desde GitHub: {response.status_code} {response.text}"
        )

    data = response.json()

    content = base64.b64decode(data["content"]).decode("utf-8-sig")
    sha = data["sha"]

    return content, sha


def save_csv(content, sha):
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json"
    }

    encoded_content = base64.b64encode(
        content.encode("utf-8")
    ).decode("utf-8")

    body = {
        "message": "Actualizar polizas_actuaria.csv desde la API",
        "content": encoded_content,
        "sha": sha,
        "branch": GITHUB_BRANCH
    }

    response = requests.put(
        github_url(),
        headers=headers,
        json=body
    )

    if response.status_code not in (200, 201):
        raise HTTPException(
            status_code=500,
            detail=f"No fue posible actualizar el CSV en GitHub: {response.status_code} {response.text}"
        )

    return response.json()


def parse_csv(content):
    lines = content.strip().splitlines()

    headers = lines[0].split(",")

    rows = []

    for line in lines[1:]:
        values = line.split(",")

        row = dict(zip(headers, values))
        rows.append(row)

    return headers, rows


def build_csv(headers, rows):
    lines = [",".join(headers)]

    for row in rows:
        lines.append(
            ",".join(str(row[h]) for h in headers)
        )

    return "\n".join(lines) + "\n"


#Convierte las filas del CSV (todo texto) en la tabla de pandas con sus tipos
def armar_data_base(headers, rows):
    tabla=pd.DataFrame(rows, columns=headers)
    for c in ["id","cliente_id","edad","siniestros"]:
        tabla[c]=tabla[c].astype(int)
    for c in ["prima_anual","suma_asegurada","ingreso_anual"]:
        tabla[c]=tabla[c].astype(float)
    return tabla


#Carga inicial de las pólizas desde el CSV de GitHub
contenido_inicial, sha_inicial = get_csv()
headers_inicial, rows_inicial = parse_csv(contenido_inicial)
data_base=armar_data_base(headers_inicial, rows_inicial)

usuarios={}

#Clientes en memoria
clientes={}

#Siguiente id de cliente: el máximo existente (en pólizas y clientes creados) más 1
def siguiente_cliente_id():
    ids=[int(data_base["cliente_id"].max())] if len(data_base)>0 else []
    ids+=list(clientes.keys())
    return max(ids, default=0)+1

app=FastAPI()

@app.get("/")
def saludo():
    return{"mensaje":"bienvenido a mi proyecto finald de computo en la nube"}

#Devuelve las polizas

@app.get("/polizas")
def mostrar_db():
    return data_base.to_dict()

#Filtra las polizas segun id y busca la que coincida
@app.get("/encontrar_poliza")
def hallar(n):
    n=int(n)
    Fila=data_base[data_base["id"]==n].to_dict()
    return Fila

#Filtra las polizas segun estado y busca las que coincidan
@app.get("/Encontrar_por_estado")
def hallar_estado(estado):
    estado_m=estado.lower()
    estado_A=estado.capitalize()
    Fila=data_base[data_base["estado"]==estado_A].to_dict()
    return Fila

#Filtra las polizas segun el tipo de seguro y busca las que coincidan
@app.get("/Encontrar_por_seguro")
def hallar_seguro(Seguro):
    Seguro_S=Seguro.strip()
    Seguro_m=Seguro_S.lower()
    Seguro_B=Seguro_m.split(" ")
    Seguro_A = [i.capitalize() for i in Seguro_B]
    Seguro_J=" ".join(Seguro_A)
    if Seguro_J=="Gastos Medicos":
        Seguro_J="Gastos Médicos"
        Fila=data_base[data_base["tipo_seguro"]==Seguro_J].to_dict()
        return Fila
    else:
        Fila=data_base[data_base["tipo_seguro"]==Seguro_J].to_dict()
        return Fila


#Clase cliente
class Cliente(BaseModel):
    nombre: str
    edad: int
    sexo: str
    estado: str
    ingreso_anual: float

#Crea un cliente nuevo con id automático
@app.post("/crear_cliente")
def crear_cliente(datos:Cliente=Depends()):
    nuevo_id=siguiente_cliente_id()
    cliente={"cliente_id":nuevo_id,
             "nombre":datos.nombre,
             "edad":datos.edad,
             "sexo":datos.sexo,
             "estado":datos.estado,
             "ingreso_anual":datos.ingreso_anual}
    clientes[nuevo_id]=cliente
    return cliente

#Devuelve los clientes
@app.get("/clientes")
def mostrar_clientes():
    return list(clientes.values())

#Busca un cliente por id
@app.get("/encontrar_cliente/{n}")
def hallar_cliente(n:int):
    if n not in clientes:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return clientes[n]


#Clase poliza
class Poliza(BaseModel):
    edad: int
    sexo: str
    estado: str
    tipo_seguro: str
    prima_anual: float
    suma_asegurada: float
    siniestros: int
    ingreso_anual: float

#Creamos un objeto Poliza con el modelo previo
@app.post("/crear_poliza")
def poliza(datos:Poliza=Depends()):
    global data_base
    content, sha = get_csv()
    headers, rows = parse_csv(content)
    data_base=armar_data_base(headers, rows)
    cliente_id=siguiente_cliente_id()
    nuevo_id=max([int(row["id"]) for row in rows], default=0)+1
    datos_Poliza={"id":nuevo_id,
                  "cliente_id":cliente_id,
                  "edad":datos.edad,
                  "sexo":datos.sexo,
                  "estado":datos.estado,
                  "tipo_seguro":datos.tipo_seguro,
                  "prima_anual":datos.prima_anual,
                  "suma_asegurada":datos.suma_asegurada,
                  "siniestros":datos.siniestros,
                  "ingreso_anual":datos.ingreso_anual}
    rows.append(datos_Poliza)
    new_content=build_csv(headers, rows)
    save_csv(new_content, sha)
    data_base=armar_data_base(headers, rows)
    return datos_Poliza

#altera un objeto poliza
@app.put("/actualizar_poliza/{n}")
def reemplazar_poliza(n:int, datos:Poliza=Depends()):
    global data_base
    content, sha = get_csv()
    headers, rows = parse_csv(content)
    encontrado=False
    for row in rows:
        if int(row["id"])==n:
            row["edad"]=datos.edad
            row["sexo"]=datos.sexo
            row["estado"]=datos.estado
            row["tipo_seguro"]=datos.tipo_seguro
            row["prima_anual"]=datos.prima_anual
            row["suma_asegurada"]=datos.suma_asegurada
            row["siniestros"]=datos.siniestros
            row["ingreso_anual"]=datos.ingreso_anual
            encontrado=True
            break
    if not encontrado:
        raise HTTPException(status_code=404, detail="Póliza no encontrada")
    new_content=build_csv(headers, rows)
    save_csv(new_content, sha)
    data_base=armar_data_base(headers, rows)
    Fila=data_base[data_base["id"]==n].to_dict()
    return Fila

#
class PolizaParcial(BaseModel):
    cliente_id: Optional[int]=None
    edad: Optional[int]=None
    sexo: Optional[str]=None
    estado: Optional[str]=None
    tipo_seguro: Optional[str]=None
    prima_anual: Optional[float]=None
    suma_asegurada: Optional[float]=None
    siniestros: Optional[int]=None
    ingreso_anual: Optional[float]=None

@app.patch("/modificar_poliza/{n}")
def modificar_poliza(n:int, datos:PolizaParcial=Depends()):
    global data_base
    content, sha = get_csv()
    headers, rows = parse_csv(content)
    Cambios=datos.model_dump(exclude_none=True)
    encontrado=False
    for row in rows:
        if int(row["id"])==n:
            row.update(Cambios)
            encontrado=True
            break
    if not encontrado:
        raise HTTPException(status_code=404, detail="Póliza no encontrada")
    if len(Cambios)==0:
        raise HTTPException(status_code=400, detail="No se envió ningún campo para modificar")
    new_content=build_csv(headers, rows)
    save_csv(new_content, sha)
    data_base=armar_data_base(headers, rows)
    Fila=data_base[data_base["id"]==n].to_dict()
    return Fila


@app.delete("/eliminar_poliza/{n}")
def eliminar_poliza(n:int):
    global data_base
    content, sha = get_csv()
    headers, rows = parse_csv(content)
    nuevos_rows=[row for row in rows if int(row["id"])!=n]
    if len(nuevos_rows)==len(rows):
        raise HTTPException(status_code=404, detail="Póliza no encontrada")
    new_content=build_csv(headers, nuevos_rows)
    save_csv(new_content, sha)
    data_base=armar_data_base(headers, nuevos_rows)
    return {"mensaje":"Póliza "+str(n)+" eliminada"}


class Usuario(BaseModel):
    usuario: str
    contrasena: str

@app.post("/crear_usuario")
def crear_usuario(datos:Usuario=Depends()):
    if datos.usuario in usuarios:
        raise HTTPException(status_code=400, detail="El usuario ya existe")
    Hash=hashlib.sha256(datos.contrasena.encode("utf-8")).hexdigest()
    usuarios[datos.usuario]=Hash
    return {"mensaje":"Usuario creado","usuario":datos.usuario}

@app.post("/login")
def iniciar_sesion(datos:Usuario=Depends()):
    if datos.usuario not in usuarios:
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    Hash=hashlib.sha256(datos.contrasena.encode("utf-8")).hexdigest()
    if Hash!=usuarios[datos.usuario]:
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    return {"mensaje":"Inicio de sesión exitoso","usuario":datos.usuario}


@app.get("/prima_promedio_seguro")
def prima_promedio_seguro():
    Resultado=data_base.groupby("tipo_seguro")["prima_anual"].mean().round(2)
    return Resultado.to_dict()

@app.get("/total_polizas_seguro")
def total_polizas_seguro():
    Resultado=data_base.groupby("tipo_seguro")["id"].count()
    return Resultado.to_dict()

@app.get("/total_siniestros_seguro")
def total_siniestros_seguro():
    Resultado=data_base.groupby("tipo_seguro")["siniestros"].sum()
    return Resultado.to_dict()

@app.get("/prima_promedio_estado")
def prima_promedio_estado():
    Resultado=data_base.groupby("estado")["prima_anual"].mean().round(2)
    return Resultado.to_dict()

@app.get("/suma_promedio_seguro")
def suma_promedio_seguro():
    Resultado=data_base.groupby("tipo_seguro")["suma_asegurada"].mean().round(2)
    return Resultado.to_dict()

@app.get("/frecuencia_siniestros_seguro")
def frecuencia_siniestros_seguro():
    Siniestros=data_base.groupby("tipo_seguro")["siniestros"].sum()
    Polizas=data_base.groupby("tipo_seguro")["id"].count()
    Frecuencia=(Siniestros/Polizas).round(4)
    return Frecuencia.to_dict()


@app.get("/riesgo")
def analizar_riesgo(tipo_seguro:Optional[str]=None, estado:Optional[str]=None, sexo:Optional[str]=None, edad_min:Optional[int]=None, edad_max:Optional[int]=None):
    Grupo=data_base
    if tipo_seguro is not None:
        Seguro_S=tipo_seguro.strip()
        Seguro_m=Seguro_S.lower()
        Seguro_B=Seguro_m.split(" ")
        Seguro_A=[i.capitalize() for i in Seguro_B]
        Seguro_J=" ".join(Seguro_A)
        if Seguro_J=="Gastos Medicos":
            Seguro_J="Gastos Médicos"
        Grupo=Grupo[Grupo["tipo_seguro"]==Seguro_J]
    if estado is not None:
        Grupo=Grupo[Grupo["estado"].str.lower()==estado.strip().lower()]
    if sexo is not None:
        Grupo=Grupo[Grupo["sexo"]==sexo.strip().upper()]
    if edad_min is not None:
        Grupo=Grupo[Grupo["edad"]>=edad_min]
    if edad_max is not None:
        Grupo=Grupo[Grupo["edad"]<=edad_max]
    if len(Grupo)==0:
        raise HTTPException(status_code=404, detail="No hay pólizas con esos filtros")
    Numero=len(Grupo)
    Siniestros=int(Grupo["siniestros"].sum())
    Resultado={"numero_polizas":Numero,
               "prima_promedio":round(float(Grupo["prima_anual"].mean()),2),
               "total_siniestros":Siniestros,
               "frecuencia_siniestros":round(Siniestros/Numero,4),
               "suma_asegurada_promedio":round(float(Grupo["suma_asegurada"].mean()),2)}
    return Resultado


@app.get("/resumen")
def resumen_cartera():
    Numero=len(data_base)
    if Numero==0:
        raise HTTPException(status_code=404, detail="La cartera no tiene pólizas")
    Siniestros=int(data_base["siniestros"].sum())
    Distribucion=data_base.groupby("tipo_seguro")["id"].count()
    Porcentaje=(Distribucion/Numero*100).round(2)
    Resultado={"numero_polizas":Numero,
               "prima_promedio":round(float(data_base["prima_anual"].mean()),2),
               "suma_asegurada_promedio":round(float(data_base["suma_asegurada"].mean()),2),
               "total_siniestros":Siniestros,
               "frecuencia_siniestros":round(Siniestros/Numero,4),
               "distribucion_por_seguro":Distribucion.to_dict(),
               "distribucion_porcentual":Porcentaje.to_dict()}
    return Resultado


#Dibuja la gráfica con matplotlib y la devuelve como imagen PNG
def dibujar(datos):
    fig, ax = plt.subplots(figsize=(10,6))
    if datos["tipo_grafica"]=="barras":
        ax.bar(datos["x"],datos["y"])
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    else:
        ax.scatter(datos["x"],datos["y"])
    ax.set_title(datos["titulo"])
    ax.set_xlabel(datos["etiqueta_x"])
    ax.set_ylabel(datos["etiqueta_y"])
    fig.tight_layout()
    Imagen=BytesIO()
    fig.savefig(Imagen, format="png")
    plt.close(fig)
    Imagen.seek(0)
    return StreamingResponse(Imagen, media_type="image/png", headers={"Content-Disposition":"inline; filename=grafica.png"})

#Para que /docs sepa que estos endpoints devuelven una imagen
IMAGEN={200:{"content":{"image/png":{}}}}


@app.get("/grafica_prima_seguro", response_class=StreamingResponse, responses=IMAGEN)
def grafica_prima_seguro():
    Resultado=data_base.groupby("tipo_seguro")["prima_anual"].mean().round(2)
    return dibujar({"titulo":"Prima promedio por tipo de seguro",
            "tipo_grafica":"barras",
            "etiqueta_x":"Tipo de seguro",
            "etiqueta_y":"Prima promedio",
            "x":Resultado.index.tolist(),
            "y":Resultado.values.tolist()})

@app.get("/grafica_siniestros_estado", response_class=StreamingResponse, responses=IMAGEN)
def grafica_siniestros_estado():
    Resultado=data_base.groupby("estado")["siniestros"].sum()
    return dibujar({"titulo":"Número de siniestros por estado",
            "tipo_grafica":"barras",
            "etiqueta_x":"Estado",
            "etiqueta_y":"Siniestros",
            "x":Resultado.index.tolist(),
            "y":Resultado.values.tolist()})

@app.get("/grafica_edad_prima", response_class=StreamingResponse, responses=IMAGEN)
def grafica_edad_prima():
    return dibujar({"titulo":"Edad contra prima anual",
            "tipo_grafica":"dispersion",
            "etiqueta_x":"Edad",
            "etiqueta_y":"Prima anual",
            "x":data_base["edad"].tolist(),
            "y":data_base["prima_anual"].tolist()})


#Columnas numéricas con las que se pueden hacer histogramas
columnas_cuantitativas=["edad","prima_anual","suma_asegurada","siniestros","ingreso_anual"]

#Histograma de una columna cuantitativa de las pólizas
@app.get("/graficas/histograma", response_class=StreamingResponse, responses=IMAGEN)
def grafica_histograma(bins:int, columna_x:str):
    if columna_x in columnas_cuantitativas:
        fig, ax = plt.subplots()
        ax.hist(data_base[columna_x].dropna(), bins)
        ax.set_title("Distribución de "+columna_x)
        ax.set_xlabel(columna_x)
        ax.set_ylabel("Frecuencia")

        imagen = BytesIO()
        fig.savefig(imagen, format="png", bbox_inches="tight")
        plt.close(fig)
        imagen.seek(0)

        return StreamingResponse(imagen, media_type="image/png")
    else:
        raise HTTPException(status_code=403, detail="No se pueden las cualitativas")


#Trae a valor presente la suma asegurada de una póliza: VP = suma_asegurada/(1+tasa)^anios
@app.get("/valor_presente_suma")
def valor_presente_suma(n:int, tasa:float, anios:float):
    if n not in data_base["id"].values:
        raise HTTPException(status_code=404, detail="Póliza no encontrada")
    if tasa<=-1:
        raise HTTPException(status_code=400, detail="La tasa debe ser mayor a -1 (por ejemplo 0.05 para 5%)")
    if anios<0:
        raise HTTPException(status_code=400, detail="Los años no pueden ser negativos")
    Suma=float(data_base[data_base["id"]==n].iloc[0]["suma_asegurada"])
    Factor=1/(1+tasa)**anios
    return {"id":n,
            "suma_asegurada":Suma,
            "tasa":tasa,
            "anios":anios,
            "factor_descuento":round(Factor,6),
            "valor_presente":round(Suma*Factor,2)}
