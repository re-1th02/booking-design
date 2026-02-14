"""City model."""
from sqlalchemy import Column, String, Index
from database.connection import Base
from models.base import BaseModel


class City(Base, BaseModel):
    """City/Airport model."""
    __tablename__ = "cities"
    
    code = Column(String(3), unique=True, nullable=False, index=True)  # IATA code
    name = Column(String(100), nullable=False)
    timezone = Column(String(50))
    
    __table_args__ = (
        Index('idx_city_name', 'name'),
    )
