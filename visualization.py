
import plotly.graph_objects as go


def create_architecture_figure():

    fig = go.Figure()

    components = [
        {
            "name": "KEYBOARD",
            "x": -4, "y": 0, "z": 0,
            "color": "#F06AAB"
        },
        {
            "name": "REGISTER BANK",
            "x": 0, "y": 0, "z": 0,
            "color": "#A83D70"
        },
        {
            "name": "CPU",
            "x": 4, "y": 0, "z": 0,
            "color": "#F06AAB"
        },
        {
            "name": "INTERRUPT",
            "x": 0, "y": 3, "z": 0,
            "color": "#D58BB5"
        }
    ]

    def add_box(x, y, z, name, color):

        dx, dy, dz = 1.5, 1.2, 1

        vertices = [
            [x-dx/2, y-dy/2, z-dz/2],
            [x+dx/2, y-dy/2, z-dz/2],
            [x+dx/2, y+dy/2, z-dz/2],
            [x-dx/2, y+dy/2, z-dz/2],
            [x-dx/2, y-dy/2, z+dz/2],
            [x+dx/2, y-dy/2, z+dz/2],
            [x+dx/2, y+dy/2, z+dz/2],
            [x-dx/2, y+dy/2, z+dz/2]
        ]

        faces = [
            [0, 1, 2], [0, 2, 3],
            [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4],
            [2, 3, 7], [2, 7, 6],
            [1, 2, 6], [1, 6, 5],
            [0, 3, 7], [0, 7, 4]
        ]

        fig.add_trace(go.Mesh3d(
            x=[v[0] for v in vertices],
            y=[v[1] for v in vertices],
            z=[v[2] for v in vertices],
            i=[f[0] for f in faces],
            j=[f[1] for f in faces],
            k=[f[2] for f in faces],
            color=color,
            opacity=0.9,
            flatshading=True,
            hovertext=name,
            hoverinfo="text",
            showscale=False
        ))

        fig.add_trace(go.Scatter3d(
            x=[x],
            y=[y],
            z=[z + 0.8],
            mode="text",
            text=[name],
            textfont=dict(
                size=13,
                color="#F7EAF2"
            ),
            showlegend=False,
            hoverinfo="skip"
        ))

    for component in components:
        add_box(
            component["x"],
            component["y"],
            component["z"],
            component["name"],
            component["color"]
        )

    connections = [
        ([-3.25, -1.0], [0, 0]),
        ([1.0, 3.25], [0, 0]),
        ([0, 0], [0.6, 2.4])
    ]

    for xs, ys in connections:
        fig.add_trace(go.Scatter3d(
            x=xs,
            y=ys,
            z=[0, 0],
            mode="lines+markers",
            line=dict(
                color="#F06AAB",
                width=6
            ),
            marker=dict(size=3),
            showlegend=False,
            hoverinfo="skip"
        ))

    fig.update_layout(
        height=520,
        paper_bgcolor="#0A0911",
        plot_bgcolor="#0A0911",
        margin=dict(l=0, r=0, t=20, b=0),
        scene=dict(
            bgcolor="#0A0911",
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            zaxis=dict(visible=False),
            aspectmode="manual",
            aspectratio=dict(x=2, y=1.3, z=0.8),
            camera=dict(
                eye=dict(x=1.6, y=1.5, z=1.2)
            )
        ),
        showlegend=False
    )

    return fig
