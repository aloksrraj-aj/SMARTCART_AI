from typing import List, Optional
from pydantic import BaseModel


class CartRequest(BaseModel):
    products: List[int]
    pincode: Optional[str] = None
    city: Optional[str] = None