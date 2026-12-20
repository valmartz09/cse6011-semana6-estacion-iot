from pydantic import BaseModel, ConfigDict, Field


class DatosSensor(BaseModel):
    __tablename__ = "datos_sensor"
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    temp: float | None = Field(None, ge=-40, le=85)
    presion: float | None = Field(None, ge=300, le=1100)
    humedad: float | None = Field(None, ge=0, le=100)
    id_sensor: int | None = Field(None, ge=-32768, le=32767)
