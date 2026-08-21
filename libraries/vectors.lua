sin,cos,atan,rad,deg=math.sin,math.cos,math.atan,math.rad,math.deg
local pi=math.pi
local pi2=pi*2
s=screen
function ijkfromeuler(ex,ey,ez)
local cx,sx,cy,sy,cz,sz=cos(ex),sin(ex),cos(ey),sin(ey),cos(ez),sin(ez)
local i,j,k=
{x=cy*cz,y=cy*sz,z=-sy},
{x=sx*sy*cz-cx*sz,y=sx*sy*sz+cx*cz,z=sx*cy},
{x=cx*sy*cz+sx*sz,y=cx*sy*sz-sx*cz,z=cx*cy}
return i,j,k
end
function tolocal(v,i,j,k)
return {x=dot(v,i),y=dot(v,j),z=dot(v,k)}
end
function toworld(v,i,j,k)
return add(add(multf(i,v.x),multf(j,v.y)),multf(k,v.z))
end
function mag(v)
return math.sqrt(v.x^2+v.y^2+v.z^2)
end
function dot(a,b)
return a.x*b.x+a.y*b.y+a.z*b.z
end
function crs(a,b)
return {x=a.y*b.z-a.z*b.y,y=a.z*b.x-a.x*b.z,z=a.x*b.y-a.y*b.x}
end
function norm(v)
return multf(v,1/mag(v))
end
function proj(a,b)
return multf(norm(b),dot(a,norm(b)))
end
function vec(x,y,z)
return {x=x or 0,y=y or 0,z=z or 0}
end
function add(a,b)
return vec(a.x+b.x,a.y+b.y,a.z+b.z)
end
function mult(a,b)
return vec(a.x*b.x,a.y*b.y,a.z*b.z)
end
function multf(a,n)
return vec(a.x*n,a.y*n,a.z*n)
end
function invert(a)
return multf(a,-1)
end
function euler_from_ijk(i,j,k)
local roll=atan2(j.z,i.z)
local pitch=atan2(-k.z,math.sqrt(k.x^2+k.y^2))
local yaw=atan2(k.y,k.x)
return roll,pitch,yaw
end
function subt(a,b)
return add(a,invert(b))
end
function atan2(y,x)
if x>0 then
return atan(y/x)
elseif x<0 and y>=0 then
return atan(y/x)+math.pi
elseif x<0 and y<0 then
return atan(y/x)-math.pi
elseif x==0 and y>0 then
return math.pi/2
elseif x==0 and y<0 then
return -math.pi/2
else
return 0
end
end
function rotate_vector(v, axis, angle)
    -- Вращение вектора вокруг оси на угол (в радианах) по формуле Родрига
    local k = norm(axis)  -- нормализуем ось
    local cos_a = cos(angle)
    local sin_a = sin(angle)
    
    -- v_rot = v*cos(a) + (k × v)*sin(a) + k*(k·v)*(1 - cos(a))
    local v_cos = multf(v, cos_a)
    local cross = crs(k, v)
    local cross_sin = multf(cross, sin_a)
    local dot_kv = dot(k, v)
    local k_dot = multf(k, dot_kv * (1 - cos_a))
    
    return add(add(v_cos, cross_sin), k_dot)
end

