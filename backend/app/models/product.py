from sqlalchemy import Column, Integer, String, Text, Boolean, ForeignKey
from sqlalchemy.orm import relationship

from app.database.base import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String, nullable=False)

    brand = Column(String, nullable=False)

    image = Column(String, nullable=True)

    unit = Column(String, nullable=False)

    category_id = Column(Integer, ForeignKey("categories.id"))

    description = Column(Text, nullable=True)

    shelf_life = Column(String, nullable=True)

    ingredients = Column(Text, nullable=True)

    storage_instructions = Column(String, nullable=True)

    country_of_origin = Column(String, nullable=True)

    live_synced = Column(Boolean, default=False)

    category = relationship("Category")